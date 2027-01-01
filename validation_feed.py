"""Kraken public spot observations, isolated from Coinbase candles and paper decisions."""
import json
import math
import time
from contextlib import closing
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import journal
from btc_stream import PRODUCTS


def public(method, **params):
    url = 'https://api.kraken.com/0/public/'+method
    if params:
        url += '?'+urlencode(params)
    with urlopen(Request(url,headers={'User-Agent':'LiquidityBot/1.0'}),timeout=8) as response:
        body = json.load(response)
    if body['error']:
        raise ValueError('Kraken API error')
    return body['result']


def pairs():
    spot = public('AssetPairs')
    wanted = {p.replace('BTC-', 'XBT-').replace('-', '/'): p for p in PRODUCTS}
    return {wanted[info['wsname']]: key for key,info in spot.items()
            if info.get('wsname') in wanted and info.get('status')=='online'}


def compare(db, product, key, now):
    end = int((now-60)//60)*60
    data = public('OHLC',pair=key,interval=1,since=end-900)
    rows = data[key]
    seen = set()
    values = []
    for stamp,o,h,l,c,_,v,n in rows[:-1]:  # Last candle is still in progress.
        if not end-900 <= stamp < end:
            continue
        o,h,l,c,v = map(float,(o,h,l,c,v))
        if (stamp%60 or stamp in seen or not all(map(math.isfinite,(o,h,l,c,v)))
                or not 0<l<=min(o,c)<=max(o,c)<=h or v<0 or n<0):
            raise ValueError('invalid shadow candle')
        seen.add(stamp)
        if n and v:
            values.append((stamp,product,o,h,l,c,v))
    received = time.time()
    with db:
        db.executemany('''INSERT INTO kraken_shadow VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT DO NOTHING''', [(*row,received) for row in values])
        db.execute('DELETE FROM kraken_shadow WHERE stamp<?',(end-7*86400,))
        matched = db.execute('''SELECT k.stamp,k.c,c.c FROM kraken_shadow k
            JOIN crypto_minutes c USING(stamp,product) WHERE k.product=? AND k.stamp>=?
            AND k.stamp<? AND c.v>0 AND c.c>0 ORDER BY k.stamp''',(product,end-900,end)).fetchall()
    return dict(pair=product, end=end, observed=len(values), matched=len(matched),
                max_close_diff_bp=max((round(abs(k/c-1)*10000,3) for _,k,c in matched),default=None))


def watch(target):
    from telemetry import emit
    mapping = {}
    refresh = 0
    with closing(journal.connect(target)) as db:
        while True:
            if time.time()>=refresh:
                try:
                    mapping = pairs()
                    refresh = time.time()+3600
                    emit('lb_shadow_pairs',pairs=sorted(mapping),unsupported=sorted(set(PRODUCTS)-mapping.keys()))
                except Exception as exc:
                    emit('lb_shadow_error',level='warn',error=type(exc).__name__)
                    time.sleep(300)
                    continue
            for product,key in mapping.items():
                time.sleep(3)
                try:
                    emit('lb_shadow',**compare(db,product,key,time.time()))
                except Exception as exc:
                    emit('lb_shadow_error',level='warn',pair=product,error=type(exc).__name__)
            time.sleep(300)
