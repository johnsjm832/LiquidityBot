"""Offline, one decision per instrument per morning. No execution permissions."""
from collections import Counter
from decimal import Decimal as D
import json
from pathlib import Path

from core_data import SPLITS, UNIVERSE, complete
from engine import Signal, Policy, execute_day
from experiment import outcome
from lab import panel
from strategies import contextual

WINDOWS = (30, 45, 60)
FAMILIES = ('retest', 'sweep', 'momentum', 'reversion')
ROUTES = {'QQQ': ('retest', 'momentum'), 'SPY': ('sweep', 'reversion'),
          'BTC': ('retest', 'sweep')}


def setups(symbol, bars):
    """Use first 15 minutes as reference and the latest five as confirmation."""
    if symbol not in ROUTES or len(bars) not in WINDOWS:
        return {}
    opening, prior, last = bars[:15], bars[15:-5], bars[-5:]
    high, low = max(b.high for b in opening), min(b.low for b in opening)
    width = high - low
    if width <= 0:
        return {}
    close = last[-1].close
    vwap = sum(b.turnover for b in bars) / sum(b.volume for b in bars)
    floor, ceiling = min(b.low for b in last), max(b.high for b in last)
    rising = sum(b.volume for b in last) > sum(b.volume for b in bars[-10:-5])
    result = {}
    for side in (1, -1):
        edge, opposite = (high, low) if side == 1 else (low, high)
        near, far = (floor, ceiling) if side == 1 else (ceiling, floor)
        if side*(close-last[0].opening) <= 0:
            continue
        trend = side*(close-vwap) > 0 and side*(close-bars[0].opening) > 0
        if trend and side*(close-edge) > 0:
            if side*(near-edge) <= 0 and any(side*(b.close-edge)>0 for b in prior):
                result['retest'] = Signal(side, width/2)
            if rising:
                result['momentum'] = Signal(side, width/2)
        if low < close < high:
            if side*(near-opposite) < 0 and side*(far-edge) < 0:
                result['sweep'] = Signal(side, width/2)
            if (floor >= low and ceiling <= high and side*(vwap-close) >= width/4
                    and side*(near-opposite) <= width/4):
                result['reversion'] = Signal(side, width/4, reward=side*(vwap-close)/(width/4))
    return result


def choose(symbol, bars, families=None):
    found = setups(symbol, bars)
    for name in ROUTES.get(symbol, ()) if families is None else families:
        if name in found:
            return name, found[name]
    return None


def simulate(day, symbol, bars, policy, families=None):
    # Create a fresh callback for each replay. Never retry after a rejected signal.
    seen = []
    def decide(key, prefix):
        if not seen and len(prefix) in WINDOWS:
            pick = choose(key, prefix, families)
            if pick:
                seen.append((pick[0],len(prefix),pick[1].side))
                return pick[1]
    trades, skipped = execute_day(day, {symbol:bars}, decide, policy, policy.capital)
    return seen, trades, skipped


def compare():
    report = {}
    for split in SPLITS:
        for day, group in panel(Path('data'), split):
            for symbol, bars in group.items():
                if symbol not in UNIVERSE:
                    continue
                counts = report.setdefault(symbol, Counter())
                counts['days'] += 1
                # Same data horizon for every arm, including delayed entries.
                if not complete(bars[:91],day,required=91):
                    counts['excluded'] += 1
                    continue
                data = bars[:91]
                def add(label, trades):
                    for trade in trades:
                        counts[label+'/n'] += 1
                        counts[label+'/R'] += outcome(trade)
                p = Policy()
                add('original',execute_day(day,{symbol:data},contextual,p,p.capital)[0])
                for family in FAMILIES:
                    add(family,simulate(day,symbol,data,p,(family,))[1])
                for label, policy in [('adaptive',p),('delay',Policy(delay=1)),
                        ('cost',Policy(etf_bps=D(2),btc_bps=D(14))),
                        ('both',Policy(allow_short=True))]:
                    seen, trades, skipped = simulate(day,symbol,data,policy)
                    add(label,trades)
                    if label == 'adaptive':
                        counts['signals'] += len(seen)
                        counts.update(skipped)
                        add(split,trades)
                    if label == 'both':
                        add('short',[t for t in trades if t['side']==-1])
    return {s:{k:float(round(v,4)) if isinstance(v,D) else v for k,v in c.items()}
            for s,c in report.items()}


if __name__ == '__main__':
    print(json.dumps(compare(),indent=2,sort_keys=True))
