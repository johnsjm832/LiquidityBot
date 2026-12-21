"""Read only the selected research universe. Keep raw provider files local."""
import csv
import hashlib
import json
import zipfile
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D
from pathlib import Path
from typing import NamedTuple

from sessions import NY

UNIVERSE = ("QQQ", "SPY", "BTC")
EXPERIMENTAL = ("SPCX",)
SPLITS = {"history": ("2025-09-01", "2025-12-01"), "development": ("2025-12-01", "2026-03-01"), "validation": ("2026-03-01", "2026-06-01")}


class Bar(NamedTuple):
    stamp: int
    opening: D
    high: D
    low: D
    close: D
    volume: D
    turnover: D


def start(day):
    return int(datetime.combine(day, time(9, 30), NY).timestamp())


def complete(bars, day, *, required=150):
    if not 1 <= required <= 150 or len(bars) != required:
        return False
    first = start(day)
    for i, b in enumerate(bars):
        if (b.stamp != first + i * 60 or not all(x.is_finite() for x in b[1:])
                or not 0 < b.low <= min(b.opening, b.close) <= max(b.opening, b.close) <= b.high
                or b.volume <= 0 or b.turnover <= 0):
            return False
    return True


def inputs(root, split):
    first, end = map(date.fromisoformat, SPLITS[split])
    pins = json.loads(Path(__file__).with_name("core_pins.json").read_text())[split]
    for text, digest in sorted(pins["iex"].items()):
        day = date.fromisoformat(text)
        if not first <= day < end:
            raise ValueError("unexpected equity date")
        path = root / "iex" / (text + ".csv")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"revised IEX input {day}")
        buckets = {"QQQ": [], "SPY": []}
        for pair, stamp, o, h, l, c, v, vw in csv.reader(raw.decode("ascii").splitlines()):
            buckets[pair].append(Bar(int(stamp), D(o), D(h), D(l), D(c), D(v), D(v)*D(vw)))
        for pair, bars in buckets.items():
            yield pair, day, bars

    folder = {"history":"earlier", "development":"monthly", "validation":"later"}[split]
    day = first
    while day < end:
        name = f"BTCUSDT-1m-{day:%Y-%m}.zip"
        path = root / folder / name
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != pins["btc"][name]:
                raise ValueError(f"revised BTC input {name}")
            with zipfile.ZipFile(stream) as archive, archive.open(name[:-4]+".csv") as data:
                month = day.month
                while day.month == month:
                    bars = []
                    midnight = (day - date(1970, 1, 1)).days * 86400
                    first_bar = start(day)
                    for i in range(1440):
                        fields = data.readline(2048).decode("ascii").split(",")
                        stamp = midnight + i * 60
                        if (len(fields) != 12 or int(fields[0]) != stamp*1000000
                                or int(fields[6]) != (stamp+60)*1000000-1):
                            raise ValueError(f"bad BTC timestamps {day}")
                        if first_bar <= stamp < first_bar + 9000:
                            bars.append(Bar(stamp, *map(D, fields[1:6]), D(fields[7])))
                    yield "BTC", day, bars
                    day += timedelta(days=1)
                if data.read(1):
                    raise ValueError("unexpected monthly data")
