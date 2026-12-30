"""Read-only portfolio scoring and deterministic forward quote benchmarks."""
import journal
from collections import Counter
import hashlib
import json
import math
import struct
from decimal import Decimal
from random import Random
from statistics import mean

import live_bars
from crypto_screen import DAY
from timing import COMMON

HORIZON = 7200
WINDOW = 28*DAY
DRAWS = 1000


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tape25(
        pair TEXT, received REAL, exchange REAL, bid REAL, ask REAL, UNIQUE(pair,received))""")
    db.execute('CREATE INDEX IF NOT EXISTS tape25_time ON tape25(received)')
    db.execute("""CREATE TABLE IF NOT EXISTS tape_ticks(
        pair TEXT, received REAL, exchange REAL, bid REAL, ask REAL, sequence INTEGER,
        UNIQUE(pair,received,sequence))""")
    db.execute('CREATE INDEX IF NOT EXISTS tape_ticks_time ON tape_ticks(received)')
    db.execute('CREATE TABLE IF NOT EXISTS cohort25(id INTEGER PRIMARY KEY, start INTEGER)')
    db.execute("""CREATE TABLE IF NOT EXISTS marks25(
        stamp INTEGER, pair TEXT, btc TEXT, bid REAL, ask REAL, received REAL,
        PRIMARY KEY(stamp,pair)) WITHOUT ROWID""")



def archive(db, now, books):
    """Copy overlapping 90 s slices away from the quote and decision workers."""
    intervals = set()
    for book in books:
        rows = db.execute(f"""SELECT payload FROM {book}
            WHERE state='open' OR (state='closed' AND closed_at>=?)""",(now-90,))
        for payload, in rows:
            r = json.loads(payload)
            if 'quote_count' in r:
                intervals.add((r['pair'],max(now-90,r['at']),min(now,r.get('out',now))))
    # Keep the full primary-key sort order, including tied receipt times.
    # SQLite otherwise drops the constant product from ORDER BY and sorts
    # sequence ties in a temporary B-tree. Unary + leaves the text key intact.
    for pair,lo,hi in intervals:
        for source, dest, extra in (('fast_ticks','tape_ticks',',sequence'),('fast_quotes','tape25','')):
            db.execute(f"""INSERT INTO {dest}(pair,received,exchange,bid,ask{extra})
                SELECT product,received,exchange,bid,ask{extra} FROM {source}
                WHERE {'' if isinstance(db,journal.Session) else '+'}product=? AND received BETWEEN ? AND ? AND {live_bars.FRESH}
                ORDER BY received,product{extra} ON CONFLICT DO NOTHING""",(pair,lo,hi))
    for table in ('tape25','tape_ticks'):
        db.execute(f"DELETE FROM {table} WHERE received<?",(now-7*DAY,))
    # Legacy quotes age out first. Do not migrate or rewrite the existing journal.
    if isinstance(db, journal.Session):
        # PostgreSQL consumes identities on conflicts. Bound by real rows, never sequence gaps.
        for table, limit in (('tape_ticks',500000),('tape25',None)):
            if limit is None:
                if not db.execute('SELECT 1 FROM tape25 LIMIT 1').fetchone():
                    break
                limit = 500000-db.execute('SELECT count(*) FROM tape_ticks').fetchone()[0]
            db.execute(f'''DELETE FROM {table} WHERE rowid <=
                (SELECT rowid FROM {table} ORDER BY rowid DESC LIMIT 1 OFFSET ?)''',(limit,))
        return
    db.execute("DELETE FROM tape_ticks WHERE rowid <= (SELECT max(rowid) FROM tape_ticks)-500000")
    if db.execute("SELECT 1 FROM tape25 LIMIT 1").fetchone():
        remaining = 500000 - db.execute("SELECT count(*) FROM tape_ticks").fetchone()[0]
        db.execute("DELETE FROM tape25 WHERE rowid <= (SELECT max(rowid) FROM tape25)-?",(remaining,))


def digest(previous, quote):
    """Fingerprint the exact ordered sequence of accepted observations across restarts."""
    stamp, exchange, bid, ask, sequence = quote
    data = struct.pack('!ddddq',stamp,exchange,bid,ask,sequence if sequence is not None else -1)
    return hashlib.sha256(bytes.fromhex(previous)+data).hexdigest()


def observations(db, trade, after=0):
    stamp, _, seq = str(after).partition(',')
    stamp, seq = float(stamp), int(seq) if seq else 2**63-1
    if not math.isfinite(stamp) or not 0<=seq<2**63:
        raise ValueError('invalid cursor')
    args = (trade['pair'],trade['at'],trade['last'],stamp,seq)
    return db.execute("""SELECT received,exchange,bid,ask,sequence FROM tape_ticks
        WHERE pair=? AND received BETWEEN ? AND ? AND (received,sequence)>(?,?)
        UNION ALL SELECT received,exchange,bid,ask,NULL FROM tape25
        WHERE pair=? AND received BETWEEN ? AND ? AND received>?
        ORDER BY received,sequence NULLS FIRST""",args+args[:-1])


def tape(db, trade, after):
    if not trade or 'quote_count' not in trade:
        raise ValueError('no eligible trade')
    rows = observations(db,trade,after).fetchmany(1001)
    cursor = None
    if len(rows)>1000:
        stamp, *_, seq = rows[999]
        cursor = stamp if seq is None else f'{stamp},{seq}'
    return dict(pair=trade['pair'],bar=trade['bar'],accepted=trade['quote_count'],
                columns=['received','exchange','bid','ask','sequence'],rows=rows[:1000],after=cursor)


def verify(db, trade):
    """Replay a closed 20–23 fill independently of the portfolio worker."""
    if not trade:
        raise ValueError('select a trade')
    if 'quote_digest' not in trade:
        return dict(status='legacy')
    if trade['state']!='closed':
        return dict(status='open')
    if trade.get('sequence') is None:
        return dict(status='incomplete')
    signature, count = '', 0
    previous = trade['entry_sequence']-1
    entry, units, rate = trade['entry'], trade['units'], .001
    floor = entry*(1+rate)/(1-rate)
    price, distance = Decimal(str(entry)), Decimal(str(trade['distance']))
    stop, target = float(price-distance), float(price+2*distance)
    armed = False
    high, low = entry, entry
    reason = None
    for q in observations(db,trade):
        stamp, exchange, bid, ask, seq = q
        if seq is None or seq<=previous or seq>trade['sequence']:
            continue
        previous, count = seq, count+1
        signature = digest(signature,q)
        high, low = max(high,bid), min(low,bid)
        if count==1:
            first = q
            continue
        if reason:
            continue
        if bid>=max(floor,entry+trade['distance']):
            armed, stop = True, floor
        if bid<=stop:
            reason = 'trail' if armed else 'stop'
        elif bid>=target:
            reason = 'target'
        elif stamp-trade['at']>=trade['hold']:
            reason = 'timeout'
        if reason:
            exit_quote = q
    result = dict(accepted=trade['quote_count'],replayed=count)
    if count<trade['quote_count']:
        return dict(status='incomplete',**result)
    if not reason or count!=trade['quote_count'] or signature!=trade['quote_digest']:
        return dict(status='mismatch',**result)
    _, _, bid, ask, _ = exit_quote
    costs = (entry+bid)*units*rate
    checks = dict(entry=first==(trade['at'],trade['entry_exchange'],trade['entry_bid'],entry,
                               trade['entry_sequence']),
                  exit=exit_quote==(trade['out'],trade['exit_exchange'],trade['exit'],trade['exit_ask'],
                           trade['sequence']), reason=reason==trade['reason'],rate=trade['rate']==rate)
    expected = dict(costs=costs, net=(bid-entry)*units-costs, stop=stop, target=target,
                    spread_cost=(entry-trade['entry_bid']+ask-bid)*units/2,
                    mfe=(high-entry)*units, mae=(low-entry)*units)
    checks.update({k:math.isclose(trade[k],v,abs_tol=1e-9) for k,v in expected.items()})
    return dict(status='verified' if all(checks.values()) else 'mismatch',
                checks=checks,gap=trade['gap'],**result)


def capture(db, now, beat, records, books=()):
    """After the entry deadline freeze the first fresh quote in seconds (5,15]."""
    bar = int(now//60)*60
    if 'start' not in beat:
        with db:
            db.execute('INSERT INTO cohort25 VALUES(1,?) ON CONFLICT DO NOTHING', (bar+60,))
        beat['start'] = db.execute('SELECT start FROM cohort25 WHERE id=1').fetchone()[0]
    if now < bar+20 or bar < beat['start'] or beat.get('sample') == bar:
        return
    context = {r['pair']:r['btc'] for r in records(db,'bar=?',(bar,),'paper20') if 'btc' in r}
    first = {}
    for pair in COMMON:
        ticks = live_bars.quote_rows(db,pair,bar+5,bar+15)
        quote = next((q for q in ticks if q[1]>bar+5),None)
        ticks.close()
        if quote:
            received, _, bid, ask, _ = quote
            first[pair] = (bar,pair,context.get(pair),bid,ask,received)
    with db:
        db.executemany('INSERT INTO marks25 VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING',first.values())
        db.execute('DELETE FROM marks25 WHERE stamp<?',(bar-WINDOW,))
        archive(db,now,books)
    beat['sample'] = bar
    if first:
        beat['marks'] = bar


def net_bp(ask, bid, rate):
    return 10000*((bid-ask)-(bid+ask)*rate)/ask


def passive(db, start, end, rate):
    bounds = db.execute("""SELECT min(stamp),max(stamp) FROM (
        SELECT stamp FROM marks25 WHERE stamp BETWEEN ? AND ?
        GROUP BY stamp HAVING count(*)=?) AS complete_marks""", (start,end,len(COMMON))).fetchone()
    if bounds[0] == bounds[1]:
        return None
    rows = db.execute("""SELECT a.pair,a.ask,b.bid FROM marks25 a JOIN marks25 b
        ON a.pair=b.pair WHERE a.stamp=? AND b.stamp=?""",bounds)
    per_pair = {pair:net_bp(ask,bid,rate) for pair,ask,bid in rows}
    return dict(start=bounds[0],end=bounds[1],bp=mean(per_pair.values()),pairs=per_pair)


def matched(db, entries, start, end, rate):
    """Compare the same two-hour quote test on actual entry bars and earlier days."""
    signals, controls = [], []
    counts = Counter()
    for r in entries:
        bar = r['bar']
        if bar + HORIZON > end:
            counts['pending'] += 1
            continue
        stamps = range(bar,start-1,-DAY)
        placeholders = ','.join('?' for _ in stamps)
        pairs = db.execute(f"""SELECT a.stamp,a.ask,b.bid FROM marks25 a
            JOIN marks25 b ON a.pair=b.pair AND b.stamp=a.stamp+?
            WHERE a.pair=? AND a.stamp IN ({placeholders}) AND a.btc=?
            ORDER BY a.stamp""",(HORIZON,r['pair'],*stamps,r['btc'])).fetchall()
        if not pairs or pairs[-1][0] != bar:
            counts['missing'] += 1
            continue
        if len(pairs) == 1:
            counts['unmatched'] += 1
            continue
        previous = [net_bp(ask,bid,rate) for _,ask,bid in pairs[:-1]]
        rng = Random(f"forward25/{r['pair']}/{bar}")
        controls.append(mean(rng.choices(previous,k=DRAWS)))
        signals.append(net_bp(*pairs[-1][1:],rate))
        counts['prior_days'] += len(previous)
    return dict(n=len(signals),signal=mean(signals) if signals else None,
                random=mean(controls) if controls else None,draws=DRAWS,
                pending=counts['pending'],missing=counts['missing'],
                unmatched=counts['unmatched'],prior_days=counts['prior_days'])


def summarize(rows):
    pnl = peak = drawdown = gains = losses = 0.
    for r in sorted(rows,key=lambda t:(t['out'],t['pair'])):
        pnl += r['net']
        peak = max(peak,pnl)
        drawdown = max(drawdown,peak-pnl)
        gains += max(0.,r['net'])
        losses += max(0.,-r['net'])
    fees = sum(t['costs'] for t in rows)
    spread = sum(t['spread_cost'] for t in rows)
    return dict(n=len(rows),net=pnl,gross=pnl+fees,fees=fees,spread=spread,
                expectancy=pnl/len(rows) if rows else None,drawdown=drawdown,
                factor=gains/losses if losses else None,gaps=sum(t['gap'] for t in rows),
                stressed=pnl-fees)


def report(db, book, now, records, books, rate):
    epoch = db.execute('SELECT start FROM cohort25 WHERE id=1').fetchone()
    end = int((now-20)//60)*60
    if not epoch or end < epoch[0]:
        return None
    start = max(epoch[0],end-WINDOW+60)
    results = []
    selected = []
    for name in books:
        entries = records(db,"bar BETWEEN ? AND ? AND state IN ('closed','open')",(start,end),name)
        if name == book:
            selected = entries
        closed = [r for r in entries if r['state']=='closed']
        results.append(dict(book=name,open=len(entries)-len(closed),**summarize(closed)))
    split = end-14*DAY+60
    settled = [r for r in selected if r['state']=='closed']
    statuses = db.execute('SELECT state,count(*) FROM '+book+' WHERE bar>? AND bar<=? GROUP BY state',
                          (max(epoch[0]-1,end-DAY),end))
    return dict(start=start,end=end,portfolios=results,statuses=dict(statuses),
                history=summarize([r for r in settled if r['bar']<split]),
                recent=summarize([r for r in settled if r['bar']>=split]),
                passive=passive(db,start,end,rate), matched=matched(db,selected,start,end,rate))
