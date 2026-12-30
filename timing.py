"""Research-only independent entry clocks, quote costs and like-for-like diagnostics."""
import journal
import json
from math import ceil
from statistics import median
from flex import aggregate

COMMON = ('BTC-USD','ETH-USD','SOL-USD')
RULES = dict.fromkeys(COMMON, ('1m breakout','5m sweep','15m retest','1h breakout'))
VERSION = 'stream-1'


def candidate(db, pair, bar, trend):
    # Prefer the longest qualifying clock. Every test uses fully closed bars.
    rows = None
    for size,name in zip((60,15,5,1),reversed(RULES[pair])):
        if bar%(size*60):
            continue
        if rows is None:
            # Six bars of the longest clock due cover every shorter fallback.
            rows = db.execute("""SELECT stamp,o,h,l,c,v FROM crypto_minutes
                WHERE stamp>=? AND stamp<? AND product=? AND v>0 ORDER BY stamp""",
                (bar-6*size*60,bar,pair)).fetchall()
        data = rows[-6*size:]
        if len(data)!=6*size or any(r[0]!=bar-(len(data)-i)*60 for i,r in enumerate(data)):
            continue
        bars = [aggregate(data[i:i+size]) for i in range(0,len(data),size)]
        b = bars[-1]
        high = max(x.h for x in bars[:-1])
        low = min(x.l for x in bars[:-1])
        level = max(x.h for x in bars[:-2])
        if size==15:
            trigger = bars[-2].c>level and b.l<=level<b.c
        elif size==5:
            trigger = b.l<low<b.c and b.c>b.o
        else:
            trigger = b.c>high and b.v>sum(x.v for x in bars[:-1])/5
        if not trigger:
            continue
        distance = sum(x.h-x.l for x in bars)/6
        state = 'BTC down' if trend=='down' else 'waiting'
        return dict(rule=name, state=state, distance=distance, hold={1:900,5:1800,15:3600,60:7200}[size])
    return dict(state='no setup')


def protect(row, stamp, bid, book):
    # Same-entry alternative on Build 19. Never rewrite the actual trade.
    if book not in ('paper19','paper20') or 'cost_exit' in row:
        return
    rate = row['rate']
    floor = row['entry']*(1+rate)/(1-rate)
    if bid>=max(floor,row['entry']+row['distance']):
        row['armed'] = True
        if book=='paper20' and floor>row['stop']:
            row.setdefault('initial_stop',row['stop'])
            row['stop'] = floor
            row.setdefault('trail',[]).append([stamp,floor])
    elif row.get('armed') and bid<=floor:
        row.update(cost_exit=stamp,cost_bid=bid,
                   cost_net=(bid-row['entry']-(bid+row['entry'])*rate)*row['units'])


def distribution(values):
    if not values:
        return dict(n=0,median=None,p95=None,p99=None)
    ordered = sorted(values)
    n = len(ordered)
    return dict(n=n,median=round(median(ordered),3),
                p95=round(ordered[ceil(.95*n)-1],3),
                p99=round(ordered[ceil(.99*n)-1],3))


def timestamp(token):
    """Restore JSON integer timestamps as integers and decimal timestamps as floats."""
    return int(token) if token.isdigit() else float(token)


def diagnostics(db, now, records, book):
    start = int(now-86400)
    # Only closed positions need full payloads. Extract time tokens as text so
    # Python rounds the original decimals exactly as it does in json.loads.
    regime_field, seen_field, at_field, version_field = journal.fields(db)
    rows = db.execute(f"""SELECT bar, {regime_field}, {seen_field},
        {at_field}, CASE WHEN state='closed' THEN payload END FROM {book}
        WHERE bar>=? AND {version_field}=?""", (start,VERSION))
    timed, fills, settled = [], [], []
    missed = 0
    for bar, regime, seen, at, closed in rows:
        if regime is None:
            missed += 1
        else:
            timed.append(timestamp(seen)-bar)
        if at is not None:
            fills.append(timestamp(at)-bar)
        if closed is not None:
            settled.append(json.loads(closed))
    closes = []
    repairs = 0
    for delay,status in db.execute('SELECT delay,status FROM minute_audit WHERE stamp>=?',(start,)):
        if status in ('stream','confirmed','corrected'):
            closes.append(delay)
        repairs += status in ('repaired','corrected')
    matched = []
    def index(name):
        return {(r['pair'],r['bar']):r for r in records(db,"bar>=? AND state='closed'",(start,),name)
                if r.get('version')==VERSION and not r['gap'] and r['pair'] in COMMON}
    control, adaptive = index('paper18'), index('paper19')
    for pair in COMMON:
        keys = sorted(k for k in control.keys() & adaptive.keys() if k[0]==pair)
        matched.append(dict(pair=pair,n=len(keys),control=sum(control[k]['net'] for k in keys),
                            adaptive=sum(adaptive[k]['net'] for k in keys)))
    armed = [r for r in adaptive.values() if r.get('armed')]
    return dict(closed=len(settled),net=sum(r['net'] for r in settled),
                stressed=sum(r['double_fee_net'] for r in settled),
                spreads=sum(r['spread_cost'] for r in settled),
                decision=distribution(timed),missed=missed,fill=distribution(fills),
                close=distribution(closes),repairs=repairs,
                matched=matched,armed=len(armed),
                difference=sum(r.get('cost_net',r['net'])-r['net'] for r in armed))
