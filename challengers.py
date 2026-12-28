"""Forward-only hypotheses. Each book has independent exposure and risk."""
from decimal import Decimal as D

BOOKS = ('paper21',)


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
