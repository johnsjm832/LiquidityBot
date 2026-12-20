"""Verify the pinned lab dataset or restore missing files without overwriting local work."""
import argparse
import calendar
import hashlib
import json
import os
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from core_data import SPLITS, start
from lab import CUTOFF, ROOT, panel


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def inventory():
    manifest = json.loads((ROOT/"core_pins.json").read_text())
    if set(manifest) != set(SPLITS):
        raise ValueError("unexpected periods")
    out = {}
    for split, (a, b) in SPLITS.items():
        first, end = map(date.fromisoformat, (a, b))
        if not first < end <= CUTOFF:
            raise ValueError("reserved dates")
        group = manifest[split]
        if len(group["iex"]) != {"history":63,"development":61,"validation":63}[split]:
            raise ValueError("equity session count changed")
        for text, digest in group["iex"].items():
            if not first <= date.fromisoformat(text) < end:
                raise ValueError("unexpected trading date")
            out[Path("iex")/(text+".csv")] = digest
        folder = {"history":"earlier","development":"monthly","validation":"later"}[split]
        while first < end:
            name = f"BTCUSDT-1m-{first:%Y-%m}.zip"
            out[Path(folder)/name] = group["btc"][name]
            first = first.replace(day=calendar.monthrange(first.year, first.month)[1])
            first = date.fromordinal(first.toordinal()+1)
    if len(out) != 196:
        raise ValueError("unexpected file count")
    return out


def number(x):
    value = float(x)
    return str(int(value)) if value.is_integer() else str(value)


def equity_bytes(day, page):
    first = start(day)
    iso = lambda stamp: datetime.fromtimestamp(stamp,timezone.utc).isoformat()
    args = dict(symbols="SPY,QQQ", timeframe="1Min", feed="iex", adjustment="raw",
                start=iso(first), end=iso(first+8999), sort="asc", limit=10000)
    records = {"SPY":{}, "QQQ":{}}
    seen = set()
    while True:
        result = page(args)
        for symbol, rows in result["bars"].items():
            dest = records[symbol]
            for row in rows:
                when = datetime.fromisoformat(row["t"])
                stamp = int(when.timestamp())
                if (when.tzinfo is None or when.microsecond or stamp % 60
                        or not first <= stamp < first+9000 or stamp in dest):
                    raise ValueError("unexpected or repeated timestamp")
                fields = [symbol,str(stamp)] + [number(row[k]) for k in ("o","h","l","c","v","vw")]
                dest[stamp] = ",".join(fields)
        token = result.get("next_page_token")
        if not token:
            break
        if token in seen or len(seen) >= 300:
            raise ValueError("invalid pagination")
        seen.add(token)
        args["page_token"] = token
    return "\n".join(rows[t] for rows in records.values() for t in sorted(rows)).encode()


def fetch(relative):
    opener = build_opener(NoRedirect)
    if relative.suffix == ".zip":
        url = "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1m/"
        with opener.open(url + relative.name, timeout=45) as response:
            return response.read(9_000_000)
    headers = {k:os.environ[k.replace("-","_")] for k in ("APCA-API-KEY-ID","APCA-API-SECRET-KEY")}

    def page(args):
        request = Request("https://data.alpaca.markets/v2/stocks/bars?"+urlencode(args),
                          headers=headers)
        with opener.open(request, timeout=30) as response:
            return json.loads(response.read(2_000_000))
    return equity_bytes(date.fromisoformat(relative.stem), page)


def restore(root, provider=None):
    files = inventory()
    missing = []
    for relative, expected in files.items():
        path = root/relative
        if not path.exists():
            missing.append(relative)
            continue
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"existing data changed: {relative}")
    if missing and provider is None:
        raise ValueError(f"{len(missing)} missing files. Use --from-cache or --download")
    for relative in missing:
        raw = provider(relative)
        if hashlib.sha256(raw).hexdigest() != files[relative]:
            raise ValueError(f"rejected changed or incomplete source: {relative}")
        target = root/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            temp.write_bytes(raw)
            os.link(temp, target)
        finally:
            temp.unlink(missing_ok=True)
    counts = {split:len(panel(root,split)) for split in SPLITS}
    return dict(files=len(files), restored=len(missing), calendar_days=counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path("data"))
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--from-cache",type=Path)
    source.add_argument("--download",action="store_true")
    args = parser.parse_args()
    provider = fetch if args.download else None
    if args.from_cache:
        provider = lambda rel: (args.from_cache/rel).read_bytes()
    print(json.dumps(restore(args.root,provider),sort_keys=True))
