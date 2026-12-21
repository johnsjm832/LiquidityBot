"""Separate SpaceX research sample. Default output is coverage only."""
import argparse
import csv
import hashlib
import json
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from core_data import Bar, complete, start


def load(root=Path("data/spcx")):
    pins = json.loads(Path(__file__).with_name("spcx_pins.json").read_text())
    if len(pins) != 77:
        raise ValueError("unexpected session count")
    for text, expected in sorted(pins.items()):
        day = date.fromisoformat(text)
        if not date(2026,9,1) <= day <= date(2026,12,18):
            raise ValueError("outside pilot window")
        raw = (root / (text+".csv")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"changed file: {text}")
        bars = []
        for symbol, stamp, o, h, l, c, volume, vw in csv.reader(raw.decode("ascii").splitlines()):
            if symbol != "SPCX":
                raise ValueError("wrong instrument")
            bars.append(Bar(int(stamp),D(o),D(h),D(l),D(c),D(volume),D(volume)*D(vw)))
        yield day, bars


def audit(root=Path("data/spcx")):
    total = valid = missing = count = 0
    for day, bars in load(root):
        total += 1
        valid += complete(bars,day)
        count += len(bars)
        missing += len(set(range(start(day),start(day)+9000,60)) - {b.stamp for b in bars})
    return dict(symbol="SPCX", sessions=total, complete=valid, observed=count, missing=missing)


def panel(root=Path("data/spcx")):
    return [(day, {"SPCX":bars}) for day,bars in load(root) if complete(bars,day)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path("data/spcx"))
    print(json.dumps(audit(parser.parse_args().root)))
