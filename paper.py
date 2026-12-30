"""Builds 18–20. Long-only forward simulation from received Coinbase data. No orders."""
import journal
import json
import time
from decimal import Decimal as D
from urllib.parse import parse_qs

import benchmark25
import challengers
import flex
import live_bars
import timing
import trial24
from btc_stream import PRODUCTS as LIVE
from live_bars import quote_rows
from crypto_screen import BAR, DAY, Candle, signals
from engine import Policy, Signal, allocate

RULES = {'BTC-USD': ('sweep', 'retest'), 'ETH-USD': ('retest',),
         'ZEC-USD': ('sweep', 'momentum'), 'SOL-USD': ('momentum',)}
PRODUCTS = tuple(p for p in RULES if p in LIVE)
BOOKS = ('paper18','paper19','paper20')
POLICY = Policy(btc_bps=D(10))
GRACE = 5
ENTRY_LIMIT = 15
TTL = 60
HOLD = 3600


def interval(book):
    if book in challengers.HIGHER:
        return challengers.HIGHER[book]
    return 60 if book == 'paper20' or book in challengers.BOOKS else BAR


def init_paper(db):
    if isinstance(db, journal.Session):
        return  # PostgreSQL schema is created atomically at import.
    with db:
        trial24.init(db)
        benchmark25.init(db)
        for book in BOOKS + challengers.BOOKS:
            db.execute(f'''CREATE TABLE IF NOT EXISTS {book} (
            bar INTEGER, pair TEXT, state TEXT, payload TEXT, closed_at REAL, PRIMARY KEY(bar,pair))''')
            db.execute(f'CREATE INDEX IF NOT EXISTS {book}_state ON {book}(state,closed_at)')


def save(db, row, book='paper18'):
    db.execute(f'''INSERT INTO {book} VALUES (?,?,?,?,?) ON CONFLICT(bar,pair)
                  DO UPDATE SET state=excluded.state,payload=excluded.payload,closed_at=excluded.closed_at''',
               (row['bar'], row['pair'], row['state'], json.dumps(row, allow_nan=False), row.get('out')))


def records(db, where, args=(), book='paper18'):
    if where == '1':
        where = 'TRUE'
    return [json.loads(r[0]) for r in db.execute(
        f'SELECT payload FROM {book} WHERE '+where, args)]


def history(db, pair, bar):
    rows = db.execute('''SELECT stamp,o,h,l,c,v FROM crypto_minutes
        WHERE stamp>=? AND stamp<? AND product=? ORDER BY stamp''',
        (bar-6*BAR, bar, pair)).fetchall()
    if len(rows) != 90 or any(r[0] != bar-6*BAR+i*60 or r[5] <= 0 for i,r in enumerate(rows)):
        return []
    bars = []
    for i in range(0, 90, 15):
        part = rows[i:i+15]
        bars.append(Candle(part[0][1], max(x[2] for x in part), min(x[3] for x in part),
                           part[-1][4], sum(x[5] for x in part)))
    return bars


def context(bars):
    move = bars[-1].c - bars[-4].o
    width = sum(b.h-b.l for b in bars[-4:]) / 4
    regime = 'up' if move > width else 'down' if move < -width else 'range'
    return regime, move / bars[-4].o


def decide(pair, bars, btc, bar, now):
    regime, change = context(bars)
    trend, benchmark = context(btc)
    row = dict(pair=pair, bar=bar, seen=now, regime=regime, btc=trend,
               change=change, benchmark=benchmark, state='no setup')
    flags = signals(bars)
    rule = next((name for name in RULES[pair] if flags[name]), None)
    if not rule:
        return row
    row['rule'] = rule
    if pair != 'BTC-USD' and trend == 'down':
        row['state'] = 'BTC down'
    elif pair == 'ETH-USD' and change <= benchmark:
        row['state'] = 'lags BTC'
    elif rule == 'momentum' and regime != 'up':
        row['state'] = 'trend filter'
    elif rule == 'sweep' and regime == 'down':
        row['state'] = 'downtrend'
    else:
        row.update(state='waiting', distance=sum(b.h-b.l for b in bars)/6)
    return row


def budget(db, now, book='paper18'):
    start = int(now//DAY)*DAY
    # Reserve every entry's planned loss for the entire day, even after a win.
    # Carry open positions across midnight and charge gap overruns on exit.
    rows = records(db, "state='open' OR (state='closed' AND closed_at>=?)", (start,), book)
    used = exposure = D(0)
    active = set()
    for r in rows:
        used += max(D(str(r['planned'])), -D(str(r.get('net', 0))))
        if r['state'] == 'open':
            active.add(r['pair'])
            exposure += D(str(r['notional']))
    return active, POLICY.capital*POLICY.portfolio-exposure, POLICY.capital*POLICY.daily-used


def enter(db, row, quote, now, book='paper18'):
    stamp, exchange, bid, ask = quote[:4]
    sequence = quote[4] if len(quote)>4 else None
    if book in challengers.BOOKS:
        if not challengers.clears_costs(row, bid, ask, POLICY.btc_bps / 10000):
            return
    if db.execute(f"SELECT 1 FROM {book} WHERE state='closed' AND closed_at>=?", (stamp,)).fetchone():
        row['state'] = 'overlapping settlement'
        return
    active, room, remaining = budget(db, now, book)
    if row['pair'] in active:
        row['state'] = 'already open'
        return
    if len(active) >= 2 or remaining <= D('0.01') or room <= D('0.01'):
        row['state'] = 'portfolio limit'
        return
    reward = D(str(row.get('reward', 2)))
    if row.get('ceiling') is not None:
        reward = (D(str(row['ceiling']))-D(str(ask))) / D(str(row['distance']))
        if reward < 1:
            row['state'] = 'limited upside'
            return
        reward = min(reward, D(3))
    # The existing engine's BTC sizing path uses fractional units and crypto costs.
    order, error = allocate('BTC', Signal(1, D(str(row['distance'])), hold=60,reward=reward),
                            D(str(ask)), POLICY, POLICY.capital, room,
                            min(POLICY.capital*POLICY.risk, remaining), require_net=True)
    if error or order['stop'] >= D(str(bid)):
        row['state'] = error or 'spread exceeds stop'
        return
    row.update({k:float(v) for k,v in order.items()})
    row.update(state='open', at=stamp, entry_exchange=exchange, exchange=exchange, entry_bid=bid,
               last=stamp, bid=bid, gap=False, sequence=sequence, entry_sequence=sequence)
    if book == 'paper20' or book in challengers.BOOKS:
        row.update(quote_count=1, mfe=0., mae=(bid-ask)*row['units'])
        if sequence is not None:
            row['quote_digest'] = benchmark25.digest('', quote)
    if book in challengers.BOOKS:
        trial24.start(db, row, book)


def advance(db, row, now, book='paper18'):
    start = row.get('last', row['seen'])
    cursor = row.get('sequence')
    quotes = quote_rows(db, row['pair'], start, now, cursor)
    if row['state'] == 'waiting':
        if now-row['bar']>ENTRY_LIMIT or row['seen']-row['bar']>=GRACE:
            row['state'] = 'expired'
        else:
            quote = next((q for q in quotes if q[1] > row['seen'] and now-min(q[0],q[1]) <= 5), None)
            if not quote:
                return
            enter(db, row, quote, now, book)
    if row['state'] == 'open':
        for quote in quotes:
            stamp, exchange, bid, ask, sequence = quote
            if not live_bars.advances(row,stamp,exchange,sequence):
                continue
            if 'quote_digest' in row:
                row['quote_digest'] = benchmark25.digest(row['quote_digest'], quote)
            row['sequence'] = sequence
            row.update(gap=row['gap'] or stamp-row['last'] > TTL,
                       bid=bid, last=stamp, exchange=exchange)
            if 'quote_count' in row:
                row['quote_count'] += 1
            if 'mfe' in row:
                mark = (bid-row['entry'])*row['units']
                row.update(mfe=max(row['mfe'], mark), mae=min(row['mae'], mark))
            if row.get('version')==timing.VERSION:
                timing.protect(row,stamp,bid,'paper20' if book in challengers.BOOKS else book)
            if book=='paper19' and bid>=row['entry']+row['distance']:
                trail = bid-row['distance']
                if trail>row['stop']:
                    row.setdefault('initial_stop',row['stop'])
                    row['stop'] = trail
                    row.setdefault('trail', []).append([stamp,trail])
            reason = (('trail' if 'trail' in row else 'stop') if bid <= row['stop'] else 'target' if bid >= row['target']
                      else 'timeout' if stamp-row['at'] >= row.get('hold', HOLD) else None)
            if reason:
                costs = (bid+row['entry'])*row['rate']*row['units']
                row.update(state='closed', out=stamp, exit_exchange=exchange, exit=bid, exit_ask=ask, reason=reason,
                           spread_cost=(row['entry']-row['entry_bid']+ask-bid)*row['units']/2,
                           double_fee_net=(bid-row['entry'])*row['units']-2*costs,
                           costs=costs, net=(bid-row['entry'])*row['units']-costs)
                break
        if start == row['last'] and cursor == row.get('sequence'):
            return
    save(db, row, book)


def higher_bars(db, pair, bar, book):
    size = interval(book) // 60
    start = bar - 6 * size * 60
    rows = db.execute("""SELECT stamp,o,h,l,c,v FROM crypto_minutes
        WHERE stamp>=? AND stamp<? AND product=? AND v>0 ORDER BY stamp""",
        (start,bar,pair)).fetchall()
    if len(rows) != 6 * size or any(r[0] != start + i*60 for i,r in enumerate(rows)):
        return []
    return [flex.aggregate(rows[i:i+size]) for i in range(0,len(rows),size)]


def products_for(book):
    if book=='paper18':
        return PRODUCTS
    if book=='paper19':
        return tuple(flex.RULES)
    return timing.COMMON


def step(db, now=None, book='paper18'):
    if book not in BOOKS + challengers.BOOKS:
        raise ValueError('unknown book')
    products = products_for(book)
    requested = time.monotonic()
    with db:
        journal.write_lock(db)
        lock_ms = round((time.monotonic()-requested)*1000, 2)
        live = now is None
        if live:
            now = time.time()
        period = interval(book)
        bar = int(now//period)*period
        # Settle before sizing. Prioritize earlier decisions, then pair name.
        for row in records(db, "state='open'", book=book):
            advance(db, row, now, book)
        pending = sorted(records(db, "state='waiting'", book=book), key=lambda r:(r['seen'],r['pair']))
        for row in pending:
            if row['pair'] not in products:
                row['state'] = 'paused'
                save(db,row,book)
            else:
                advance(db, row, now, book)
        existing = {r[0] for r in db.execute(f'SELECT pair FROM {book} WHERE bar=?', (bar,))}
        if existing.issuperset(products):
            return
        btc = history(db, 'BTC-USD', bar)
        changed = False
        for pair in products:
            if pair in existing:
                continue
            frames = flex.frames(db,pair,bar) if book=='paper19' else None
            if book in challengers.HIGHER:
                frames = higher_bars(db, pair, bar, book)
                bars = history(db, pair, bar) if frames else []
            elif book=='paper19':
                bars = frames[0] if frames else []
                if pair==flex.TAO and db.execute(
                    "SELECT 1 FROM minute_audit WHERE product=? AND stamp>=? AND stamp<? AND status='gap'",
                    (pair,bar-5400,bar)).fetchone():
                    bars = []
            else:
                bars = btc if pair == 'BTC-USD' else history(db, pair, bar)
            if now-bar >= GRACE:
                row = dict(pair=pair, bar=bar, seen=now, state='missed window' if bars and btc else 'data gap')
            elif not bars or not btc:
                continue
            else:
                if book in challengers.HIGHER:
                    row = dict(pair=pair, bar=bar, seen=now, regime=context(bars)[0],
                               btc=context(btc)[0], state='no setup')
                    challengers.breakout(row, frames, book)
                elif interval(book)==60:
                    trend,_ = context(btc)
                    row = dict(pair=pair,bar=bar,seen=now,regime=context(bars)[0],btc=trend,
                               **timing.candidate(db,pair,bar,trend))
                    if book == 'paper22':
                        challengers.route(row, bars)
                elif book=='paper19':
                    regime, change = context(bars)
                    trend, benchmark = context(btc)
                    row = dict(pair=pair,bar=bar,seen=now,regime=regime,btc=trend,
                               change=change,benchmark=benchmark)
                    def prior(rule, regime, vol):
                        closed = records(db, "state='closed' AND pair=? AND closed_at<? ORDER BY closed_at DESC",
                                         (pair,bar),book)
                        return [x['net']/x['planned'] for x in closed if not x['gap']
                                and (pair != flex.TAO or x.get('signal_version') == flex.TAO_VERSION)
                                and (x['rule'],x['regime'],x['volatility'])==(rule,regime,vol)][:50]
                    row.update(flex.evaluate(pair,frames,regime,trend,change,benchmark,prior))
                else:
                    row = decide(pair, bars, btc, bar, now)
                if book in challengers.BOOKS and row['state'] == 'waiting':
                    row.update(range15=sum(b.h-b.l for b in bars)/6, support=bars[-1].l)
                if live:
                    row['seen'] = time.time()
                if row['seen']-bar>=GRACE:
                    row = dict(pair=pair,bar=bar,seen=row['seen'],state='missed window')
            if 'regime' in row:
                audit = db.execute('SELECT status,exchange,received FROM minute_audit WHERE stamp=? AND product=?',
                                   (bar-60,pair)).fetchone()
                if audit:
                    row.update(source=audit[0],close_exchange=audit[1],close_received=audit[2])
                else:
                    row['source'] = 'archive'
            if book == 'paper19' and pair == flex.TAO:
                row['signal_version'] = flex.TAO_VERSION
            row['version'] = timing.VERSION
            if live and row['state'] in ('missed window','data gap'):
                row['lock_ms'] = lock_ms
                row['cycle_ms'] = round((now-bar)*1000)
                print('Decision skipped', book, pair, bar, row['state'],
                      'cycle_ms', row['cycle_ms'], 'lock_ms', lock_ms,
                      'decision_ms', round((row['seen']-bar)*1000), flush=True)
            save(db, row, book)
            changed = True
        return changed


def due(db, book, stamp):
    # Each portfolio has a single writer. Recheck the clock inside step after locking.
    bar = int(stamp//interval(book))*interval(book)
    if db.execute(f"SELECT 1 FROM {book} WHERE state IN ('open','waiting') LIMIT 1").fetchone():
        return True
    existing = {r[0] for r in db.execute(f'SELECT pair FROM {book} WHERE bar=?',(bar,))}
    return not existing.issuperset(products_for(book))


def run(path, beat):
    db = journal.connect(path)
    logged = 0
    while True:
        try:
            now = time.time()
            for book in BOOKS:
                changed = due(db,book,time.time()) and step(db,book=book)
                if changed or now-logged>=300:
                    period = interval(book)
                    latest = records(db,'bar=?',(int(time.time()//period)*period,),book)
                    print(book,'context',','.join(r['pair'] for r in latest if 'regime' in r),
                          'decisions',len(latest),'open',len(budget(db,now,book)[0]),
                          'sources',[r.get('source') for r in latest], 'delay_ms',[round((r['seen']-r['bar'])*1000) for r in latest if 'regime' in r],
                          flush=True)
            beat['at'] = now
            if now-logged>=300:
                with db:
                    db.execute("DELETE FROM paper20 WHERE bar<? AND state NOT IN ('closed','open')",(now-7*DAY,))
                logged = now
        except Exception as exc:
            print('Paper retry',book,getattr(exc,'sqlite_errorname',type(exc).__name__),flush=True)
        live_bars.wake.wait(.4)
        live_bars.wake.clear()


def research_cycle(db, beat, now=None):
    # Never acquire a write lock on an idle iteration.
    stamp = time.time() if now is None else now
    for book in challengers.BOOKS:
        bar = int(stamp // interval(book)) * interval(book)
        beat['stage'] = book
        if due(db,book,stamp):
            if step(db, now, book):
                print(book, 'decisions', bar, flush=True)
        beat[book] = stamp
    beat['stage'] = 'trials'
    trial24.follow(db, stamp, quote_rows, TTL)
    beat['stage'] = 'benchmarks'
    benchmark25.capture(db, stamp, beat, records, ('paper20',) + challengers.BOOKS)
    beat['stage'] = 'retention'
    if stamp - beat.get('cleaned', 0) >= 300:
        with db:
            for book in challengers.BOOKS:
                db.execute(f"DELETE FROM {book} WHERE bar<? AND state NOT IN ('open','closed')", (stamp-7*DAY,))
        beat['cleaned'] = stamp


def run_research(path, beat):
    db = journal.connect(path, timeout=1)
    while True:
        try:
            research_cycle(db, beat)
        except Exception as exc:
            print('Challenger retry',beat.get('stage'),getattr(exc,'sqlite_errorname',type(exc).__name__),flush=True)
        time.sleep(.25)


def report(db, query, now, beat, research_beat=None):
    params = parse_qs(query)
    pair = params.get('pair', ['BTC-USD'])[0]
    book = 'paper'+params.get('build',['18'])[0]
    if book not in BOOKS + challengers.BOOKS:
        raise ValueError('unknown book')
    if book in challengers.BOOKS:
        beat = (research_beat or {}).get(book, 0)
    if book in challengers.HIGHER:
        rules = dict.fromkeys(timing.COMMON, (challengers.name(book),))
    else:
        rules = timing.RULES if interval(book)==60 else RULES if book=='paper18' else flex.RULES
    if pair not in rules:
        raise ValueError('pair')
    period = interval(book)
    bar = int(now//period)*period
    db.execute('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY' if isinstance(db,journal.Session) else 'BEGIN')
    latest = {r['pair']:r for r in records(db, 'bar=?', (bar,),book)}
    _, room, left = budget(db, now, book)
    rows = records(db, "state IN ('open','closed') ORDER BY bar DESC,pair",book=book)
    trades = [r for r in rows if r['pair'] == pair][:100]
    chosen = next((r for r in trades if str(r['bar']) == params.get('bar', [''])[0]), None)
    if params.get('tape') == ['1']:
        return benchmark25.tape(db, chosen, params.get('after',['0'])[0])
    if params.get('verify') == ['1']:
        return benchmark25.verify(db, chosen)
    stats = []
    for p in rules:
        for rule in rules[p]:
            closed = [r for r in rows if r['pair']==p and r['rule']==rule and r['state']=='closed']
            groups = {flex.TAO_VERSION: []} if p == flex.TAO else {None: []}
            for r in closed:
                version = r.get('signal_version','legacy') if p == flex.TAO else None
                groups.setdefault(version, []).append(r)
            for version, group in groups.items():
                stats.append(dict(pair=p, rule=rule, signal_version=version, n=len(group),
                                  net=sum(r['net'] for r in group), wins=sum(r['net']>0 for r in group),
                                  gaps=sum(r['gap'] for r in group)))
    start = int(chosen['bar']-BAR*2 if chosen else now//60*60-7200)
    end = min(int(now), int(chosen.get('out', now))+900) if chosen else int(now)
    candles = db.execute('''SELECT stamp,o,h,l,c FROM crypto_minutes WHERE product=?
        AND stamp>=? AND stamp<? ORDER BY stamp LIMIT 180''', (pair, start, end)).fetchall()
    trials = trial24.comparisons(db, book, rows, trades) if book in challengers.BOOKS else []
    cohort = ('paper20',) + challengers.BOOKS
    score = (benchmark25.report(db, book, now, records, cohort, float(POLICY.btc_bps/10000))
             if book in cohort else None)
    return dict(score=score, trials=trials, timing=timing.diagnostics(db,now,records,book),now=now, bar=bar, period=period, beat=beat, pairs=list(rules),build=book, latest=latest,
                exposure=float(POLICY.capital*POLICY.portfolio-room), remaining=max(0,float(left)),
                positions=[r for r in rows if r['state']=='open'], stats=stats,
                trades=trades, candles=candles, start=start, end=end, pair=pair)
