"""Offline one-minute execution scenarios. No broker, portfolio or position sizing."""
import argparse
import json
import tempfile
from collections import Counter
from datetime import date, datetime, time
from decimal import Decimal
from itertools import groupby
from pathlib import Path

from audit import read_market
from replay import replay
from sessions import NY, scan
from signals import study


def resolve_exit(prices, opens, stamp, end, stop, target, sign):
    long = sign == 1
    for t in range(stamp, end, 60):
        high, low, close = prices[t]
        opening = opens[t]
        hit_stop = low <= stop if long else high >= stop
        hit_target = high >= target if long else low <= target
        if sign * (opening - stop) <= 0:
            raw, reason = opening, "gap_stop"
        elif sign * (opening - target) >= 0:
            raw, reason = target, "target"
        elif hit_stop:
            raw, reason = stop, "both_stop" if hit_target else "stop"
        elif hit_target:
            raw, reason = target, "target"
        else:
            raw, reason = close, "timeout"
            continue
        break
    return t, raw, reason


def simulate_day(bars, opens, trials, cutoff, hold, fee, spread, slip, *, delay=0, cost_limit=None):
    """Use audited contiguous bars for a single symbol and UTC date."""
    if not isinstance(delay, int) or delay < 0 or (cost_limit is not None and cost_limit < 0):
        raise ValueError("invalid delay or cost limit")
    if hold < 1 or any(not x.is_finite() or x < 0 for x in (fee, spread, slip)):
        raise ValueError("positive holding period and finite nonnegative costs required")
    friction = (fee + spread / 2 + slip) / 10000
    if friction >= 1:
        raise ValueError("per-side costs must be less than 10000 bps")
    prices = {t: (h, l, c) for t, h, l, c in bars}
    candidates = sorted((x["history"][-1]["time"], i) for i, x in enumerate(trials)
                        if x["state"] == "confirmed")
    used = set()
    available = -1
    ledger = []
    skipped = Counter()
    for stamp, group in groupby(candidates, key=lambda x: x[0]):
        stamp += delay * 60
        indices = [i for _, i in group]
        if stamp < available or stamp >= cutoff:
            skipped["overlap" if stamp < available else "closed"] += len(indices)
            continue
        eligible = [i for i in indices if trials[i]["sweep"] not in used]
        skipped["repeat"] += len(indices) - len(eligible)
        if not eligible:
            continue
        if len({trials[i]["direction"] for i in eligible}) > 1:
            skipped["conflict"] += len(eligible)
            continue
        # A single fill for simultaneous signals. Earliest sweep sets the stop.
        eligible.sort(key=lambda i: trials[i]["sweep"])
        skipped["duplicate"] += len(eligible) - 1
        trial = trials[eligible[0]]
        long = trial["direction"] == "long"
        sign = 1 if long else -1
        stop = prices[trial["sweep"] - 60][1 if long else 0]
        entry = opens[stamp]
        risk = sign * (entry - stop)
        target = entry + sign * 2 * risk
        if risk <= 0 or target <= 0:
            skipped["invalid_levels"] += 1
            continue
        # Ignore outcomes when screening. Estimate costs at both planned exits.
        if cost_limit is not None and friction * (entry + max(stop, target)) > risk * cost_limit:
            skipped["cost_limit"] += 1
            continue
        used.update(trials[i]["sweep"] for i in eligible)
        end = min(stamp + 60 * hold, cutoff)
        t, raw, reason = resolve_exit(prices, opens, stamp, end, stop, target, sign)
        available = t + 60
        gross = sign * (raw - entry)
        costs = friction * (entry + raw)
        ledger.append(dict(entry_time=stamp, exit_bar_start=t, direction=trial["direction"],
                           sweep=trial["sweep"], methods=sorted({trials[i]["method"] for i in eligible}),
                           trial_indices=eligible, entry=entry, stop=stop, target=target,
                           exit_price=raw, reason=reason, gross_r=gross / risk,
                           cost_r=costs / risk, net_r=(gross - costs) / risk))
    return ledger, +skipped


def backtest(root, samples, hours, ttl, hold, fee, spread, slip):
    results = []
    skips = Counter()
    seen = set()
    confirmations = 0
    for sample in samples:
        for name, digest in sample["pins"].items():
            if name in seen or Path(name).name != name:
                raise ValueError("duplicate or invalid archive")
            seen.add(name)
            info, bars, opens = read_market(root / name)
            if info["sha256"] != digest:
                raise ValueError(f"archive revised: {name}")
            day = date.fromisoformat(info["utc_day"])
            stop = int(datetime.combine(day, time(hours[-1]), NY).timestamp())
            events = scan(bars, hours)["sweeps"]
            trials = study(bars, events, stop, ttl)
            confirmations += sum(x["state"] == "confirmed" for x in trials)
            trades, rejected = simulate_day(bars, opens, trials, stop, hold, fee, spread, slip)
            skips.update(rejected)
            results.append(dict(archive=name, sha256=digest, trades=trades, skipped=rejected))
    if not seen:
        raise ValueError("empty sample")
    results.sort(key=lambda row: row["archive"][-14:])
    fills = [trade for row in results for trade in row["trades"]]
    if len(fills) + sum(skips.values()) != confirmations:
        raise RuntimeError("unaccounted confirmation")
    return dict(hours=hours, ttl=ttl, hold=hold, fee_bps=fee, spread_bps=spread,
                slippage_bps=slip, days=results, confirmations=confirmations, skipped=skips,
                trades=len(fills), positive=sum(x["net_r"] > 0 for x in fills),
                gross_r=sum(x["gross_r"] for x in fills), net_r=sum(x["net_r"] for x in fills))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", help="omit for temporary downloads")
    parser.add_argument("--hours", nargs=6, type=int, required=True)
    parser.add_argument("--ttl", type=int, required=True)
    parser.add_argument("--hold", type=int, required=True)
    for key in ("fee", "spread", "slip"):
        parser.add_argument("--" + key, type=Decimal, required=True, help="basis points")
    parser.add_argument("--extension", action="store_true", help="use November extension alone")
    args = parser.parse_args()
    filename = "extension_pins.json" if args.extension else "sample_pins.json"
    pins = json.loads(Path(__file__).with_name(filename).read_text())
    with tempfile.TemporaryDirectory() as folder:
        root = args.root or Path(folder)
        if args.root is None:
            for sample in pins:
                replay(sample, root)
        result = backtest(root, pins, args.hours, args.ttl, args.hold,
                          args.fee, args.spread, args.slip)
        print(json.dumps(result, default=str, sort_keys=True))
