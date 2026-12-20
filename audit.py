"""Offline audit of a single Binance spot daily one-minute archive."""
import argparse
import csv
import hashlib
import io
import json
import re
import zipfile
import zlib
from collections import deque
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


def read_market(path):
    match = re.fullmatch(r"([A-Z0-9]+)-1m-(\d{4}-\d{2}-\d{2})\.zip", path.name)
    if not match:
        raise ValueError("expected SYMBOL-1m-YYYY-MM-DD.zip")
    symbol, day = match.groups()
    expected = Path(str(path) + ".CHECKSUM").read_text().split()
    if path.stat().st_size > 8_000_000:
        raise ValueError("oversize daily archive")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if expected != [digest, path.name]:
        raise ValueError("checksum or archive name mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        if (len(members) != 1 or members[0].filename != path.stem + ".csv"
                or members[0].file_size > 4_000_000):
            raise ValueError("unexpected daily CSV layout")
        data = archive.read(members[0]).decode("ascii")

    return parse_day(data, symbol, day, digest)


def parse_day(data, symbol, day, digest):
    start = (date.fromisoformat(day) - date(1970, 1, 1)).days * 86400
    scale = 1_000_000 if day >= "2025-01-01" else 1000
    bars = []
    opens = {}
    window = deque(maxlen=3)
    gaps = {"bullish": 0, "bearish": 0}
    count = 0
    for i, row in enumerate(csv.reader(io.StringIO(data), strict=True)):
        timestamp = (start + i * 60) * scale
        if (len(row) != 12 or row[0] != str(timestamp)
                or row[6] != str(timestamp + 60 * scale - 1)):
            raise ValueError(f"row {i+1}: invalid layout, sequence or interval")
        if not all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", x) for x in row[1:6]):
            raise ValueError(f"row {i+1}: invalid OHLCV number")
        opening, high, low, close, volume = map(Decimal, row[1:6])
        if not (0 < low <= min(opening, close) <= max(opening, close) <= high):
            raise ValueError(f"row {i+1}: inconsistent OHLC")
        opens[start + i * 60] = opening
        bars.append((start + i * 60, high, low, close))
        window.append((high, low))
        if len(window) == 3:
            first_high, first_low = window[0]
            gaps["bullish"] += low > first_high
            gaps["bearish"] += high < first_low
        count += 1
    if count != 1440:
        raise ValueError(f"expected 1440 minutes, received {count}")
    return dict(status="pass", source="binance-spot", symbol=symbol, utc_day=day,
                bars=count, sha256=digest, within_day_fvg=gaps), bars, opens


def read_day(path):
    info, bars, _ = read_market(path)
    return info, bars


def inspect_day(path):
    return read_day(path)[0]


ARCHIVE_ERRORS = (OSError, ValueError, InvalidOperation, csv.Error, zipfile.BadZipFile,
                  RuntimeError, zlib.error, EOFError)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        result = inspect_day(args.archive)
    except ARCHIVE_ERRORS as error:
        print(json.dumps(dict(status="fail", reason=str(error))))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
