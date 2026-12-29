"""Rolling Coinbase minute archive. Overlap recent requests, never invent skipped minutes."""
import json
import live_bars
import math
import sqlite3
import time
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.parse import urlencode

from btc_stream import PRODUCTS, init_crypto

DAY = 86400
CHUNK = 240*60


def fetch(product,start,end):
    def iso(t):
        return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    params = urlencode(dict(start=iso(start),end=iso(end-1),granularity=60))
    url = 'https://api.exchange.coinbase.com/products/'+product+'/candles?'+params
    with urlopen(Request(url,headers={'User-Agent':'LiquidityBot/1.0'}),timeout=10) as res:
        return json.load(res)


def ingest(db,product,start,end,*,historical=False):
    if product not in PRODUCTS or start%60 or end%60 or not 0<end-start<=CHUNK:
        raise ValueError('invalid request')
    data = fetch(product,start,end)
    rows = []
    for stamp,low,high,opening,close,volume in data:
        if not start<=stamp<end:
            continue
        if (stamp%60 or not all(math.isfinite(x) for x in (low,high,opening,close,volume))
                or not 0<low<=min(opening,close)<=max(opening,close)<=high or volume<0):
            raise ValueError('invalid OHLCV')
        rows.append((stamp,product,opening,high,low,close,volume))
    if not rows:
        raise ValueError('empty candle response')
    with db:
        db.executemany('INSERT OR IGNORE INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',rows)
        if not historical:
            live_bars.reconcile(db,rows)
        if historical:
            db.execute('INSERT OR REPLACE INTO backfill VALUES(?,?)',(product,start))
    return len(rows)


def backfill(db,product,end):
    prior = db.execute('SELECT before FROM backfill WHERE product=?',(product,)).fetchone()
    before = prior[0] if prior else end
    floor = end-30*DAY
    if before>floor:
        ingest(db,product,max(floor,before-CHUNK),before,historical=True)


def coverage(db,now):
    end = (int(now)-60)//60*60
    return {p:dict(minutes=n,last=last) for p,n,last in db.execute(
        'SELECT product,count(*),max(stamp) FROM crypto_minutes WHERE stamp>=? AND stamp<? GROUP BY product',
        (end-DAY,end))}


def cleanup(db, now):
    with db:
        db.execute('DELETE FROM crypto_quotes WHERE bucket<?',(now-7*DAY,))
        db.execute('DELETE FROM minute_audit WHERE stamp<?',(now-7*DAY,))
        db.execute('DELETE FROM crypto_minutes WHERE stamp<?',(now-90*DAY,))


def archive(path, beat=None):
    db = sqlite3.connect(path)
    init_crypto(db)
    if beat is None:
        beat = {}
    recent = {}
    cleaned = 0
    while True:
        now = int(time.time())
        end = (now-3)//60*60
        for product in PRODUCTS:
            try:
                if now-recent.get(product,0)>=300:
                    count = ingest(db,product,end-CHUNK,end)
                    recent[product] = now
                    print('Coinbase',product,'closed minutes',count,'of 240',flush=True)
                else:
                    ingest(db,product,end-3*60,end)
                beat[product] = int(time.time())
                time.sleep(1)
                backfill(db,product,end)
            except Exception as exc:
                print('Archive retry',product,type(exc).__name__,getattr(exc,'sqlite_errorname',getattr(exc,'code','')),flush=True)
            time.sleep(1)
        if now-cleaned>=3600:
            try:
                cleanup(db, now)
                cleaned = now
                beat.pop('cleanup_error',None)
            except sqlite3.Error as exc:
                # Leave cleaned unchanged so the next cycle retries retention.
                beat['cleanup_error'] = getattr(exc,'sqlite_errorname',type(exc).__name__)
                print('Archive cleanup retry',beat['cleanup_error'],flush=True)
        beat['at'] = int(time.time())
        time.sleep(max(1, end+63-time.time()))
