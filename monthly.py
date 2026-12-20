"""Convert verified monthly Binance spot files into audited UTC days."""
import calendar
import hashlib
import json
import subprocess
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from audit import parse_day

PAIRS = ("BTCUSDT", "TAOUSDT", "ZECUSDT")
MONTHS = ("2025-12", "2026-01", "2026-02")


def pins():
    manifest = json.loads(Path(__file__).with_name("monthly_pins.json").read_text())
    expected = {f"{pair}-1m-{month}.zip" for pair in PAIRS for month in MONTHS}
    if set(manifest) != expected:
        raise ValueError("unexpected monthly coverage")
    return manifest


def download(root):
    def fetch(name):
        pair = name.split("-")[0]
        for suffix in (".CHECKSUM", ""):
            url = f"https://data.binance.vision/data/spot/monthly/klines/{pair}/1m/{name}{suffix}"
            subprocess.run(["curl", "-fsS", "--retry", "2", "--max-time", "45",
                            "--max-filesize", "9000000", url, "-o", str(root / (name+suffix))],
                           check=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, pins()))


def days(root):
    for name, digest in sorted(pins().items()):
        path = root / name
        if Path(str(path)+".CHECKSUM").read_text().split() != [digest, name]:
            raise ValueError(f"provider checksum changed: {name}")
        pair, month = path.stem.split("-1m-")
        count = calendar.monthrange(*map(int, month.split("-")))[1]
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"bad monthly digest: {name}")
            with zipfile.ZipFile(stream) as archive:
                if archive.namelist() != [path.stem+".csv"]:
                    raise ValueError(f"bad member: {name}")
                with archive.open(path.stem+".csv") as csv:
                    for i in range(1, count+1):
                        data = b"".join(csv.readline(2048) for _ in range(1440))
                        yield parse_day(data.decode("ascii"), pair, f"{month}-{i:02}", digest)
                    if csv.read(1):
                        raise ValueError(f"unexpected extra data: {name}")
