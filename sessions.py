"""Descriptive events for complete Binance UTC days only."""
import argparse
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from audit import ARCHIVE_ERRORS, read_day

NY = ZoneInfo("America/New_York")


def windows(hours):
    # Under both New York offsets these ranges fit within one UTC day.
    evening, asia_end, london, london_end, watch, stop = hours
    if not (20 <= evening <= 23 and 0 <= asia_end <= london < london_end
            <= watch < stop <= 19):
        raise ValueError("invalid or overlapping New York hours")
    return hours


def scan(bars, hours):
    evening, asia_end, london, london_end, watch, stop = windows(hours)
    levels = {}
    events = []
    seen = set()
    for stamp, high, low, close in bars:
        local = datetime.fromtimestamp(stamp, NY)
        h = local.hour
        if h >= evening or h < asia_end:
            session = "asia"
        elif london <= h < london_end:
            session = "london"
        elif watch <= h < stop:
            if len(levels) != 2:
                raise ValueError("missing reference session")
            hits = []
            for name, level in levels.items():
                for side, trigger in (
                    ("high", high > level["high"] > close),
                    ("low", low < level["low"] < close),
                ):
                    if trigger:
                        hits.append((name, side))
            # A repeat breach can still make a fresh opposite sweep ambiguous.
            conflict = len({side for _, side in hits}) > 1
            for name, side in hits:
                key = (name, side)
                if key not in seen:
                    seen.add(key)
                    event = dict(session=name, side=side, confirmed_at_utc_seconds=stamp + 60)
                    if conflict:
                        event["conflict"] = True
                    events.append(event)
            continue
        else:
            continue
        level = levels.setdefault(session, dict(high=high, low=low, minutes=0))
        level["high"] = max(level["high"], high)
        level["low"] = min(level["low"], low)
        level["minutes"] += 1
    return dict(levels=levels, sweeps=events)


def report(root, symbols, start, end, hours, pins=None):
    if start > end or not symbols or len(set(symbols)) != len(symbols):
        raise ValueError("invalid date interval or repeated symbol")
    expected = {f"{s}-1m-{start + timedelta(days=i)}.zip"
                for s in symbols for i in range((end - start).days + 1)}
    found = {}
    for path in root.rglob("*.zip"):
        if path.name in expected:
            if path.name in found:
                raise ValueError(f"duplicate archive: {path.name}")
            found[path.name] = path
    missing = expected - found.keys()
    if missing:
        raise ValueError(f"missing archives: {sorted(missing)}")
    if pins is not None and (not isinstance(pins, dict) or set(pins) != expected):
        raise ValueError("pin set differs from requested coverage")
    results, hashes = [], {}
    for name in sorted(found):
        info, bars = read_day(found[name])
        hashes[name] = info["sha256"]
        if pins is not None and pins[name] != hashes[name]:
            raise ValueError(f"archive revised: {name}")
        results.append({**info, **scan(bars, hours)})
    return dict(status="pass", ny_hours=hours, pins=hashes, days=results,
                bars=sum(day["bars"] for day in results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("start", type=date.fromisoformat)
    parser.add_argument("end", type=date.fromisoformat)
    parser.add_argument("symbols", nargs="+")
    parser.add_argument("--hours", type=int, nargs=6, required=True,
                        metavar=("ASIA", "END", "LONDON", "END", "WATCH", "END"))
    parser.add_argument("--pins", type=Path, help="prior JSON report")
    args = parser.parse_args()
    try:
        pins = None
        if args.pins:
            pins = json.loads(args.pins.read_text())["pins"]
            if not isinstance(pins, dict):
                raise ValueError("invalid pins")
        result = report(args.root, args.symbols, args.start, args.end, args.hours, pins)
        print(json.dumps(result, default=str, sort_keys=True))
    except (*ARCHIVE_ERRORS, KeyError, TypeError) as error:
        print(json.dumps(dict(status="fail", reason=str(error))))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
