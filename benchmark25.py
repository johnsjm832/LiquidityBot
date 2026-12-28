"""Read-only portfolio scoring and deterministic forward quote benchmarks."""
from collections import Counter
import json
import math
from random import Random
from statistics import mean

from crypto_screen import DAY
from timing import COMMON

HORIZON = 7200
WINDOW = 28*DAY
DRAWS = 1000


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tape25(
        pair TEXT, received REAL, exchange REAL, bid REAL, ask REAL, UNIQUE(pair,received))""")
    db.execute('CREATE INDEX IF NOT EXISTS tape25_time ON tape25(received)')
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
    for pair,lo,hi in intervals:
        db.execute("""INSERT OR IGNORE INTO tape25(pair,received,exchange,bid,ask)
            SELECT product,received,exchange,bid,ask FROM fast_quotes
            WHERE product=? AND received BETWEEN ? AND ? AND received-exchange BETWEEN 0 AND 5
            ORDER BY received""",(pair,lo,hi))
    db.execute("DELETE FROM tape25 WHERE received<?",(now-7*DAY,))
    db.execute("DELETE FROM tape25 WHERE rowid <= (SELECT max(rowid) FROM tape25)-500000")


def tape(db, trade, after):
    if not trade or 'quote_count' not in trade or not math.isfinite(after):
        raise ValueError('no eligible trade or invalid cursor')
    rows = db.execute("""SELECT received,exchange,bid,ask FROM tape25
        WHERE pair=? AND received BETWEEN ? AND ? AND received>? ORDER BY received LIMIT 1001""",
        (trade['pair'],trade['at'],trade['last'],after)).fetchall()
    return dict(pair=trade['pair'],bar=trade['bar'],accepted=trade['quote_count'],
                columns=['received','exchange','bid','ask'],rows=rows[:1000],
                after=rows[999][0] if len(rows)>1000 else None)


def capture(db, now, beat, records, books=()):
    """After the entry deadline freeze the first fresh quote in seconds (5,15]."""
    bar = int(now//60)*60
    if 'start' not in beat:
        with db:
            db.execute('INSERT OR IGNORE INTO cohort25 VALUES(1,?)', (bar+60,))
        beat['start'] = db.execute('SELECT start FROM cohort25 WHERE id=1').fetchone()[0]
    if now < bar+20 or bar < beat['start'] or beat.get('sample') == bar:
        return
    context = {r['pair']:r['btc'] for r in records(db,'bar=?',(bar,),'paper20') if 'btc' in r}
    ticks = db.execute("""SELECT product,bid,ask,received FROM fast_quotes
        WHERE received>? AND received<=? AND exchange>?
        AND received-exchange BETWEEN 0 AND 5 ORDER BY received""", (bar+5,bar+15,bar+5))
    first = {}
    for pair,bid,ask,received in ticks:
        if pair in COMMON:
            first.setdefault(pair,(bar,pair,context.get(pair),bid,ask,received))
    with db:
        db.executemany('INSERT OR IGNORE INTO marks25 VALUES(?,?,?,?,?,?)',first.values())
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
        GROUP BY stamp HAVING count(*)=?)""", (start,end,len(COMMON))).fetchone()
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
