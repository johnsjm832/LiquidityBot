"""Recreate the three regression samples using only digest-pinned archives."""
import json
from concurrent.futures import ThreadPoolExecutor
import subprocess
import tempfile
from datetime import date
from pathlib import Path

from sessions import report


def replay(sample, root):
    names = sample["pins"]
    symbols = sorted({name.split("-")[0] for name in names})
    dates = [date.fromisoformat(name[-14:-4]) for name in names]

    def download(name):
        symbol = name.split("-")[0]
        for file in (name + ".CHECKSUM", name):
            if Path(file).name != file or not symbol.isalnum():
                raise ValueError("invalid sample path")
            url = f"https://data.binance.vision/data/spot/daily/klines/{symbol}/1m/{file}"
            subprocess.run(["curl", "-fsS", "--retry", "2", "--max-time", "30",
                            "--max-filesize", "8000000", url, "-o", str(root / file)],
                           check=True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(download, names))
    result = report(root, symbols, min(dates), max(dates), (20, 2, 3, 8, 9, 12), names)
    return dict(start=str(min(dates)), end=str(max(dates)), bars=result["bars"],
                events=sum(len(d["sweeps"]) for d in result["days"]))


if __name__ == "__main__":
    samples = json.loads(Path(__file__).with_name("sample_pins.json").read_text())
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps([replay(s, Path(folder)) for s in samples]))
