"""Separate Binance spot proxy. Fixed 4h, daily and weekly lags, no parameter search."""
import csv
import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from statistics import correlation, fmean


def prices(folder, symbol, months):
    rows = []
    for month in months:
        path = Path('data',folder,f'{symbol}USDT-1m-{month}.zip')
        if hashlib.sha256(path.read_bytes()).hexdigest()!=Path(str(path)+'.CHECKSUM').read_text().split()[0]:
            raise ValueError('changed archive')
        with zipfile.ZipFile(path) as z:
            with z.open(z.namelist()[0]) as raw:
                for row in csv.reader(io.TextIOWrapper(raw)):
                    stamp = int(row[0])//1000000
                    if rows and stamp!=rows[-1][0]+60:
                        raise ValueError('noncontiguous time')
                    rows.append((stamp,float(row[1]),float(row[4])))
    if len(rows)%240 or rows[0][0]%14400:
        raise ValueError('partial period')
    return {rows[i][0]:rows[i+239][2]/rows[i][1]-1 for i in range(0,len(rows),240)}


def assess(folder,months):
    a,b = [prices(folder,s,months) for s in ('TAO','BTC')]
    if a.keys()!=b.keys():
        raise ValueError('timestamps differ')
    x,y = list(a.values()),list(b.values())
    xm,ym = fmean(x),fmean(y)
    beta = sum((r-xm)*(s-ym) for r,s in zip(x,y))/sum((s-ym)**2 for s in y)
    residual = [r-beta*s for r,s in zip(x,y)]
    def lag(values,k):
        return round(correlation(values[k:],values[:-k]),4)
    return dict(start=datetime.fromtimestamp(min(a),timezone.utc).isoformat(),
                bars=len(x),btc_corr=round(correlation(x,y),4),
                lags={str(4*k):dict(raw=lag(x,k),btc_adjusted=lag(residual,k)) for k in (1,6,42)})


if __name__=='__main__':
    print(json.dumps([assess('monthly',['2025-12','2026-01','2026-02']),
                      assess('later',['2026-03','2026-04','2026-05'])],indent=2))
