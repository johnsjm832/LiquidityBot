"""Exploratory Build 19 signals. Only use bars closed at the decision boundary."""
from decimal import Decimal
from statistics import fmean
from crypto_screen import Candle, BAR, signals

TAO = 'TAO-USD'
TAO_VERSION = 'reclaim-decimal-1'
RULES = {'BTC-USD': ('sweep','retest','momentum'),
         'ETH-USD': ('retest','momentum','sweep'),
         'SOL-USD': ('momentum','retest','sweep'), TAO: ('reclaim',)}


def aggregate(rows):
    return Candle(rows[0][1], max(x[2] for x in rows), min(x[3] for x in rows),
                  rows[-1][4], sum(x[5] for x in rows))


def frames(db, pair, bar):
    rows = db.execute('''SELECT stamp,o,h,l,c,v FROM crypto_minutes
        WHERE stamp>=? AND stamp<? AND product=? AND v>0 ORDER BY stamp''',
        (bar-6*BAR, bar, pair)).fetchall()
    if not rows or rows[-1][0] != bar-60:
        return None
    parts = [[] for _ in range(6)]
    for r in rows:
        parts[(r[0]-bar)//BAR+6].append(r)
    recent = rows[-5:]
    if any(len(part)<(12 if pair==TAO else 15) for part in parts) or recent[0][0]!=bar-300:
        return None
    return [aggregate(part) for part in parts], aggregate(recent), aggregate(rows[-1:]), len(rows)


def reclaim(bars):
    # Revisit a prior low after an intervening bounce, then close back above it.
    # Compare decimal prices at both inclusive boundaries without a tolerance.
    def price(x):
        return Decimal(str(x))

    base = min(price(b.l) for b in bars[:4])
    width = sum(price(b.h)-price(b.l) for b in bars[:-1]) / 5
    last = bars[-1]
    return (width > 0 and price(bars[-2].h) >= base + width and
            price(last.l) <= base + width/4 and price(last.c) > base and last.c > last.o)


def evaluate(pair, frameset, regime, trend, change, benchmark, prior):
    bars, five, one, count = frameset
    widths = [b.h-b.l for b in bars]
    distance = fmean(widths)
    ratio = sum(widths[-2:])*2 / (sum(widths[:-2]) or 1e-12)
    vol = 'expanding' if ratio>1.3 else 'contracting' if ratio<.7 else 'stable'
    result = dict(volatility=vol, minutes=count, state='no setup')
    flags = {'reclaim': reclaim(bars)} if pair == TAO else signals(bars)
    candidates = []
    for rule in RULES[pair]:
        if not flags[rule] or distance <= 0:
            continue
        fade = rule in ('sweep','reclaim')
        aligned = regime != 'down' if fade else regime == 'up'
        quality = (30 + 15*aligned + 15*(five.c>five.o) + 10*(one.c>one.o)
                   + 10*(trend!='down') + 10*(change>benchmark)
                   + 10*(vol==('stable' if fade else 'expanding')))
        past = prior(rule, regime, vol)
        adjustment = 0
        if len(past)>=20:
            adjustment = max(-5,min(5,round(10*fmean(past))))
        candidates.append((quality+adjustment,rule,len(past),adjustment))
    if not candidates:
        return result
    score, rule, n, adjustment = max(candidates)
    result.update(rule=rule,score=score,prior_n=n,adjustment=adjustment)
    if pair!='BTC-USD' and trend=='down':
        return dict(result,state='BTC down')
    if score<70 or (pair==TAO and five.c<=five.o):
        return dict(result,state='weak confirmation')
    # Nearest overhead swing high. In price discovery use a volatility extension.
    highs = [b.h for b in bars[:-1] if b.h>bars[-1].c]
    hold = 1800 if vol=='contracting' else 5400 if regime=='up' else 3600
    return dict(result,state='waiting',distance=distance,hold=hold,
                ceiling=min(highs, default=None),reward=2.5 if vol=='expanding' else 2.0)
