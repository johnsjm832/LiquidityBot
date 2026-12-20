"""Independent offline setup comparisons. No broker access."""
import argparse
import json
from collections import Counter
from decimal import Decimal as D
from pathlib import Path

from core_data import SPLITS, UNIVERSE, complete, inputs
from simulate import resolve_exit

COST_BPS = {"QQQ": D(1), "SPY": D(1), "BTC": D(7)}
METHODS = ("breakout", "momentum", "vwap")


def setups(bars):
    """Yield first signal per method using only completed candles."""
    if len(bars) < 16:
        return
    top = max(b.high for b in bars[:15])
    bottom = min(b.low for b in bars[:15])
    width = top - bottom
    if not width:
        return
    seen = set()
    volume = turnover = D(0)
    for i, bar in enumerate(bars[:119]):
        volume += bar.volume
        turnover += bar.turnover
        if i < 15:
            continue
        vwap = turnover / volume
        # Efficiency is the share of the last 15 close-to-close moves retained.
        move = bar.close - bars[i-15].close
        path = sum(abs(bars[j].close-bars[j-1].close) for j in range(i-14, i+1))
        trending = path > 0 and abs(move) >= path * D(".4")
        sign = 1 if move > 0 else -1
        signals = {}
        if bar.close > top or bar.close < bottom:
            signals["breakout"] = 1 if bar.close > top else -1
        if trending and abs(move) >= width / 2 and sign * (bar.close-vwap) > 0:
            signals["momentum"] = sign
        if (bar.close-vwap)*(bar.close-bars[i-1].close) < 0 and abs(bar.close-vwap) >= width/2:
            signals["vwap"] = 1 if bar.close < vwap else -1
        for method, direction in signals.items():
            if method not in seen:
                seen.add(method)
                yield dict(method=method, index=i, sign=direction, risk=width/2,
                           regime="trend" if trending else "mixed")


def evaluate(pair, bars, signal, delay=0):
    i = signal["index"] + 1 + delay
    entry = bars[i].opening
    stamp = bars[i].stamp
    sign, risk = signal["sign"], signal["risk"]
    stop, target = entry-sign*risk, entry+sign*2*risk
    if min(stop, target) <= 0 or delay not in (0, 1):
        raise ValueError("invalid simulation")
    prices = {b.stamp:(b.high,b.low,b.close) for b in bars}
    opens = {b.stamp:b.opening for b in bars}
    exit_bar, raw, reason = resolve_exit(prices, opens, stamp, stamp+1800, stop, target, sign)
    gross = sign*(raw-entry)/risk
    cost = COST_BPS[pair] * (entry+raw) / (10000*risk)
    return dict(**signal, stamp=stamp, entry=entry, stop=stop, target=target, exit_bar=exit_bar,
                exit_price=raw, reason=reason, gross=gross, cost=cost, net=gross-cost,
                planned_cost=COST_BPS[pair]*(entry+max(stop,target))/(10000*risk))


def metrics(rows):
    return dict(n=len(rows), wins=sum(x["net"] > 0 for x in rows),
                gross=sum(x["gross"] for x in rows), net=sum(x["net"] for x in rows),
                exits=Counter(x["reason"] for x in rows))


def selected(t):
    """Frozen after December-February development, before March-May evaluation."""
    if t["pair"] == "SPY":
        return t["method"] == "breakout" and t["regime"] == "mixed"
    if t["pair"] == "QQQ":
        return t["method"] == "vwap" and t["regime"] == "trend"
    return t["pair"] == "BTC" and t["method"] == "vwap" and t["planned_cost"] <= D(".25")


def compare(root, split):
    coverage = Counter()
    rejected = []
    ledger = []
    for pair, day, bars in inputs(root, split):
        if not complete(bars, day):
            rejected.append([pair, day.isoformat()])
            continue
        coverage[pair] += 1
        for signal in setups(bars):
            for delay in (0,1):
                trade = evaluate(pair, bars, signal, delay)
                ledger.append(dict(pair=pair, day=day.isoformat(), delay=delay, **trade))
    summary = {}
    for pair in UNIVERSE:
        summary[pair] = {}
        for method in METHODS:
            pool = [t for t in ledger if t["pair"] == pair and t["method"] == method]
            base = [t for t in pool if t["delay"] == 0]
            summary[pair][method] = dict(base=metrics(base),
                delayed=metrics([t for t in pool if t["delay"]]),
                trend=metrics([t for t in base if t["regime"]=="trend"]),
                mixed=metrics([t for t in base if t["regime"]=="mixed"]),
                screened=metrics([t for t in base if t["planned_cost"]<=D(".25")]))
    candidates = {}
    for pair in UNIVERSE:
        pool = [t for t in ledger if t["pair"] == pair and selected(t)]
        base = [t for t in pool if t["delay"] == 0]
        candidates[pair] = dict(base=metrics(base), delayed=metrics([t for t in pool if t["delay"]]),
                                double_cost=sum(t["net"]-t["cost"] for t in base))
    return dict(split=split, coverage=coverage, rejected=rejected, summary=summary,
                candidates=candidates, ledger=ledger)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=SPLITS)
    parser.add_argument("--root", type=Path, default=Path("data"))
    args = parser.parse_args()
    print(json.dumps(compare(args.root, args.split), default=str, sort_keys=True))
