"""Replay pinned samples from local storage or temporary downloads. No trading."""
import argparse
import json
import tempfile
from decimal import Decimal

from collections import Counter
from datetime import date, datetime, time
from pathlib import Path

from audit import read_day
from replay import replay
from sessions import NY, scan
from signals import study


def markouts(trials, bars, horizon):
    """Measure direction-adjusted close changes separately from signal discovery."""
    closes = {stamp + 60: close for stamp, _, _, close in bars}
    observations = []
    for index, trial in enumerate(trials):
        if trial["state"] != "confirmed":
            continue
        start = trial["history"][-1]["time"]
        end = start + horizon * 60
        sign = 1 if trial["direction"] == "long" else -1
        bps = None
        if end in closes:
            bps = sign * Decimal(10000) * (closes[end] - closes[start]) / closes[start]
        observations.append(dict(trial_index=index, start=start, end=end, gross_bps=bps))
    return observations


def run(root, samples, hours, ttl, horizon):
    if horizon < 1:
        raise ValueError("positive horizon required")
    rows = []
    totals = Counter()
    seen = set()
    for sample in samples:
        for name, digest in sample["pins"].items():
            if name in seen or Path(name).name != name:
                raise ValueError(f"duplicate or unsafe pin: {name}")
            seen.add(name)
            info, bars = read_day(root / name)
            if info["sha256"] != digest:
                raise ValueError(f"archive revised: {name}")
            events = scan(bars, hours)["sweeps"]
            day = date.fromisoformat(info["utc_day"])
            stop = int(datetime.combine(day, time(hours[-1]), NY).timestamp())
            trials = study(bars, events, stop, ttl)
            totals["bars"] += len(bars)
            totals["sweeps"] += len(events)
            for trial in trials:
                totals[trial.get("method", "excluded") + "_" + trial["state"]] += 1
            rows.append(dict(archive=name, sha256=digest, trials=trials,
                             markouts=markouts(trials, bars, horizon)))
    if not seen:
        raise ValueError("empty sample")
    return dict(hours=hours, ttl_minutes=ttl, horizon_minutes=horizon, totals=totals, days=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", help="omit to download temporary samples")
    parser.add_argument("--horizon", type=int, required=True)
    parser.add_argument("--ttl", type=int, required=True)
    parser.add_argument("--hours", type=int, nargs=6, required=True)
    args = parser.parse_args()
    samples = json.loads(Path(__file__).with_name("sample_pins.json").read_text())
    with tempfile.TemporaryDirectory() as folder:
        root = args.root or Path(folder)
        if args.root is None:
            for sample in samples:
                replay(sample, root)
        result = run(root, samples, args.hours, args.ttl, args.horizon)
        print(json.dumps(result, default=str, sort_keys=True))
