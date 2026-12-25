"""Build 18. Long-only forward simulation from received Coinbase data. No orders."""
import json
import sqlite3
import time
from decimal import Decimal as D
from urllib.parse import parse_qs

from btc_stream import PRODUCTS
from crypto_screen import BAR, DAY, Candle, signals
from engine import Policy, Signal, allocate

RULES = {'BTC-USD': ('sweep', 'retest'), 'ETH-USD': ('retest',),
         'ZEC-USD': ('sweep', 'momentum'), 'SOL-USD': ('momentum',)}
POLICY = Policy(btc_bps=D(10))
GRACE = 480
TTL = 60
HOLD = 3600


def init_paper(db):
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS paper18 (
            bar INTEGER, pair TEXT, state TEXT, payload TEXT, closed_at REAL, PRIMARY KEY(bar,pair))''')
        db.execute('CREATE INDEX IF NOT EXISTS paper18_state ON paper18(state,closed_at)')


def save(db, row):
    db.execute('INSERT OR REPLACE INTO paper18 VALUES (?,?,?,?,?)',
               (row['bar'], row['pair'], row['state'], json.dumps(row, allow_nan=False), row.get('out')))


def records(db, where, args=()):
    return [json.loads(r[0]) for r in db.execute(
        'SELECT payload FROM paper18 WHERE '+where, args)]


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


def budget(db, now):
    start = int(now//DAY)*DAY
    # Reserve every entry's planned loss for the entire day, even after a win.
    # Carry open positions across midnight and charge gap overruns on exit.
    rows = records(db, "state='open' OR (state='closed' AND closed_at>=?)", (start,))
    used = exposure = D(0)
    active = set()
    for r in rows:
        used += max(D(str(r['planned'])), -D(str(r.get('net', 0))))
        if r['state'] == 'open':
            active.add(r['pair'])
            exposure += D(str(r['notional']))
    return active, POLICY.capital*POLICY.portfolio-exposure, POLICY.capital*POLICY.daily-used


def enter(db, row, quote, now):
    stamp, exchange, bid, ask = quote
    if db.execute("SELECT 1 FROM paper18 WHERE state='closed' AND closed_at>=?", (stamp,)).fetchone():
        row['state'] = 'overlapping settlement'
        return
    active, room, remaining = budget(db, now)
    if row['pair'] in active:
        row['state'] = 'already open'
        return
    if len(active) >= 2 or remaining <= D('0.01') or room <= D('0.01'):
        row['state'] = 'portfolio limit'
        return
    # The existing engine's BTC sizing path uses fractional units and crypto costs.
    order, error = allocate('BTC', Signal(1, D(str(row['distance'])), hold=60),
                            D(str(ask)), POLICY, POLICY.capital, room,
                            min(POLICY.capital*POLICY.risk, remaining), require_net=True)
    if error or order['stop'] >= D(str(bid)):
        row['state'] = error or 'spread exceeds stop'
        return
    row.update({k:float(v) for k,v in order.items()})
    row.update(state='open', at=stamp, exchange=exchange, entry_bid=bid,
               last=stamp, bid=bid, gap=False)


def advance(db, row, now):
    start = row.get('last', row['seen'])
    # Each quote is the first received ticker in a five-second bucket.
    quotes = db.execute('''SELECT received,exchange,bid,ask FROM crypto_quotes
        WHERE bucket>=? AND bucket<=? AND product=? AND received>? AND received<=?
        AND received-exchange BETWEEN 0 AND 5 ORDER BY bucket''',
        (int(start)//5*5, int(now), row['pair'], start, now))
    if row['state'] == 'waiting':
        if now-row['seen'] > TTL:
            row['state'] = 'expired'
        else:
            quote = next((q for q in quotes if q[1] > row['seen'] and now-q[1] <= 10), None)
            if not quote:
                return
            enter(db, row, quote, now)
    if row['state'] == 'open':
        for stamp, exchange, bid, _ in quotes:
            if exchange <= row['exchange']:
                continue
            row.update(gap=row['gap'] or stamp-row['last'] > TTL,
                       bid=bid, last=stamp, exchange=exchange)
            reason = ('stop' if bid <= row['stop'] else 'target' if bid >= row['target']
                      else 'timeout' if stamp-row['at'] >= HOLD else None)
            if reason:
                costs = (bid+row['entry'])*row['rate']*row['units']
                row.update(state='closed', out=stamp, exit=bid, reason=reason,
                           costs=costs, net=(bid-row['entry'])*row['units']-costs)
                break
        if start == row['last']:
            return
    save(db, row)


def step(db, now=None):
    with db:
        db.execute('BEGIN IMMEDIATE')
        live = now is None
        if live:
            now = time.time()
        bar = int(now//BAR)*BAR
        # Settle before sizing. Prioritize earlier decisions, then pair name.
        for row in records(db, "state='open'"):
            advance(db, row, now)
        pending = sorted(records(db, "state='waiting'"), key=lambda r:(r['seen'],r['pair']))
        for row in pending:
            advance(db, row, now)
        existing = {r[0] for r in db.execute('SELECT pair FROM paper18 WHERE bar=?', (bar,))}
        if len(existing) == len(PRODUCTS):
            return
        btc = history(db, 'BTC-USD', bar)
        changed = False
        for pair in PRODUCTS:
            if pair in existing:
                continue
            bars = btc if pair == 'BTC-USD' else history(db, pair, bar)
            if now-bar >= GRACE:
                row = dict(pair=pair, bar=bar, seen=now, state='missed window' if bars and btc else 'data gap')
            elif not bars or not btc:
                continue
            else:
                row = decide(pair, bars, btc, bar, now)
                if live:
                    row['seen'] = time.time()
            save(db, row)
            changed = True
        return changed


def run(path, beat):
    db = sqlite3.connect(path)
    logged = 0
    while True:
        try:
            now = time.time()
            changed = step(db)
            beat['at'] = now
            if changed or now-logged >= 300:
                latest = records(db, 'bar=?', (int(now//BAR)*BAR,))
                print('Paper18 active', len(PRODUCTS), 'decisions', len(latest),
                      'with context', sum('regime' in r for r in latest),
                      'open', len(budget(db, now)[0]), flush=True)
                logged = now
        except Exception as exc:
            print('Paper18 retry', type(exc).__name__, flush=True)
        time.sleep(3)


def report(db, query, now, beat):
    params = parse_qs(query)
    pair = params.get('pair', ['BTC-USD'])[0]
    if pair not in PRODUCTS:
        raise ValueError('pair')
    bar = int(now//BAR)*BAR
    db.execute('BEGIN')
    latest = {r['pair']:r for r in records(db, 'bar=?', (bar,))}
    _, room, left = budget(db, now)
    rows = records(db, "state IN ('open','closed') ORDER BY bar DESC,pair")
    trades = [r for r in rows if r['pair'] == pair][:100]
    chosen = next((r for r in trades if str(r['bar']) == params.get('bar', [''])[0]), None)
    stats = []
    for p in PRODUCTS:
        for rule in RULES[p]:
            closed = [r for r in rows if r['pair']==p and r['rule']==rule and r['state']=='closed']
            stats.append(dict(pair=p, rule=rule, n=len(closed), net=sum(r['net'] for r in closed),
                              wins=sum(r['net']>0 for r in closed), gaps=sum(r['gap'] for r in closed)))
    start = int(chosen['bar']-BAR*2 if chosen else now//60*60-7200)
    end = min(int(now), int(chosen.get('out', now))+900) if chosen else int(now)
    candles = db.execute('''SELECT stamp,o,h,l,c FROM crypto_minutes WHERE product=?
        AND stamp>=? AND stamp<? ORDER BY stamp LIMIT 180''', (pair, start, end)).fetchall()
    return dict(now=now, bar=bar, beat=beat, pairs=list(PRODUCTS), latest=latest,
                exposure=float(POLICY.capital*POLICY.portfolio-room), remaining=max(0,float(left)),
                positions=[r for r in rows if r['state']=='open'], stats=stats,
                trades=trades, candles=candles, start=start, end=end, pair=pair)
