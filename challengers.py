"""Forward-only hypotheses. Each book has independent exposure and risk."""
from decimal import Decimal as D

HIGHER = {'paper23': 900, 'paper23raw': 900, 'paper23hour': 3600}
BOOKS = ('paper21', 'paper22', *HIGHER)


def clears_costs(row, bid, ask, rate):
    """One mean bar range must cover fees, the quoted spread and 1 bp reserve."""
    entry = D(str(ask))
    move = D(str(row['distance']))
    spread = entry - D(str(bid))
    fees = (2 * entry + move) * rate
    reserve = entry / 10000
    hurdle = fees + spread + reserve
    row.update(range_bp=float(10000 * move / entry), hurdle_bp=float(10000 * hurdle / entry),
               screen_bid=bid, screen_ask=ask)
    if move <= hurdle:
        row['state'] = 'range below costs'
        return False
    return True


def route(row, bars):
    """Screen the winning Build 20 clock without looking for a fallback."""
    recent = sum(b.h-b.l for b in bars[-4:]) / 4
    prior = sum(b.h-b.l for b in bars[-6:-4]) / 2
    expanding = recent > prior > 0
    row['volatility'] = 'expanding' if expanding else 'quiet'
    if row['state'] != 'waiting':
        return
    if row['btc'] == 'down' or row['regime'] == 'down':
        row['state'] = 'downtrend'
    elif row['rule'] == '5m sweep':
        if row['regime'] != 'range' or not expanding:
            row['state'] = 'needs expanding range'
    elif row['btc'] != 'up' or row['regime'] != 'up':
        row['state'] = 'needs joint uptrend'


def name(book):
    return '1h breakout' if HIGHER[book] == 3600 else '15m breakout'


def breakout(row, bars, book):
    current = bars[-1]
    prior = bars[:-1]
    if current.c <= max(b.h for b in prior) or current.v <= sum(b.v for b in prior)/5:
        return
    row.update(rule=name(book), distance=sum(b.h-b.l for b in bars)/6, hold=7200)
    if row['btc'] == 'down':
        row['state'] = 'BTC down'
    elif book == 'paper23' and (row['btc'] != 'up' or row['regime'] != 'up'):
        row['state'] = 'needs joint uptrend'
    else:
        row['state'] = 'waiting'
