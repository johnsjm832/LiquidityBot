"""Build 5 offline comparison. All parameters are illustrative regression inputs."""
import argparse
import json
import tempfile
from collections import Counter, defaultdict, deque
from datetime import date, datetime, time
from decimal import Decimal as D
from pathlib import Path

from monthly import days, download, pins
from sessions import NY, scan
from signals import study
from simulate import resolve_exit, simulate_day

HOURS = (20, 2, 3, 8, 9, 12)
FEE, SPREAD, SLIP = D(5), D(2), D(1)
COST = (FEE + SPREAD / 2 + SLIP) / 10000
LIMIT = D("0.25")
# method, extra latency in minutes, maximum fee/spread/slippage in R
SCENARIOS = {
    "baseline": (None, 0, None),
    "delayed": (None, 1, None),
    "screened": (None, 0, LIMIT),
    "screened_delayed": (None, 1, LIMIT),
    "FVG": ("FVG", 0, None),
    "IFVG": ("IFVG", 0, None),
}


def size_ledger(trades, capital=D(10000)):
    """Fixed initial capital, fractional units, no compounding or risk recycling."""
    if capital <= 0 or not capital.is_finite():
        raise ValueError("positive capital required")
    orders = []
    remaining = {}
    for x in sorted(trades, key=lambda t: (t["entry_time"], t["symbol"])):
        day = x["day"]
        budget = min(remaining.setdefault(day, capital / 100), capital / 400)
        if budget <= 0:
            continue
        risk = abs(x["entry"] - x["stop"])
        planned = risk + COST * (x["entry"] + x["stop"])
        reservation = min(budget, capital / 4 * planned / x["entry"])
        qty = reservation / planned
        remaining[day] -= reservation
        orders.append(dict(symbol=x["symbol"], entry_time=x["entry_time"], units=qty,
                           planned_loss=reservation, pnl=qty * risk * x["net_r"]))
    return orders


def control(trade, previous):
    """Nearest earlier same-symbol day with no recent reference sweep."""
    sign = 1 if trade["direction"] == "long" else -1
    width = abs(trade["entry"] - trade["stop"]) / trade["entry"]
    clock = datetime.fromtimestamp(trade["entry_time"], NY).time()
    for day, opens, prices, hits in reversed(previous):
        stamp = int(datetime.combine(day, clock, NY).timestamp())
        if any(t in hits for t in range(stamp-30*60, stamp+1, 60)):
            continue
        entry = opens[stamp]
        risk = entry * width
        stop, target = entry - sign * risk, entry + sign * 2 * risk
        end = min(stamp + 1800, int(datetime.combine(day, time(HOURS[-1]), NY).timestamp()))
        _, raw, reason = resolve_exit(prices, opens, stamp, end, stop, target, sign)
        net = (sign * (raw-entry) - COST * (raw+entry)) / risk
        return dict(entry_time=stamp, reason=reason, net_r=net)
    return None


def summarize(trades, skipped):
    trades.sort(key=lambda t: (t["entry_time"], t["symbol"]))
    matched = [t for t in trades if t["control"] is not None]
    orders = size_ledger(trades)
    metrics = dict(count=len(trades), gross_r=sum(t["gross_r"] for t in trades),
                   net_r=sum(t["net_r"] for t in trades), positive=sum(t["net_r"] > 0 for t in trades),
                   matched=len(matched), matched_r=sum(t["net_r"] for t in matched),
                   control_r=sum(t["control"]["net_r"] for t in matched),
                   sized_count=len(orders), sized_pnl=sum(t["pnl"] for t in orders))
    return dict(metrics=metrics, trades=trades, skips=skipped, sized=orders)


def compare(root):
    ledgers = defaultdict(list)
    skips = defaultdict(Counter)
    history = defaultdict(lambda: deque(maxlen=7))
    for info, bars, opens in days(root):
        day = date.fromisoformat(info["utc_day"])
        pair = info["symbol"]
        split = "later" if day >= date(2026, 2, 1) else "early"
        prior = history[split, pair]
        cutoff = int(datetime.combine(day, time(HOURS[-1]), NY).timestamp())
        session = scan(bars, HOURS)
        trials = study(bars, session["sweeps"], cutoff, 30)
        for label, (method, latency, limit) in SCENARIOS.items():
            pool = [t for t in trials if method is None or t.get("method") == method]
            fills, rejected = simulate_day(bars, opens, pool, cutoff, 30, FEE, SPREAD, SLIP,
                                           delay=latency, cost_limit=limit)
            if len(fills) + sum(rejected.values()) != sum(t["state"] == "confirmed" for t in pool):
                raise RuntimeError("missing confirmation")
            skips[split, label].update(rejected)
            for trade in fills:
                trade.update(day=day.isoformat(), symbol=pair, control=control(trade, prior))
            ledgers[split, label].extend(fills)
        # Include repeat sweeps too. No later candle affects control eligibility.
        prices = {stamp: (h, l, c) for stamp, h, l, c in bars if cutoff-3*3600 <= stamp < cutoff}
        hits = {t + 60 for t, (h, l, c) in prices.items()
                if any(h > v["high"] > c or l < v["low"] < c for v in session["levels"].values())}
        prior.append((day, opens, prices, hits))
    return {split: {label: summarize(ledgers[split, label], skips[split, label])
                    for label in SCENARIOS} for split in ("early", "later")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", help="local monthly ZIP folder")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        root = args.root or Path(folder)
        if args.root is None:
            download(root)
        print(json.dumps(dict(pins=pins(), results=compare(root)), default=str, sort_keys=True))
