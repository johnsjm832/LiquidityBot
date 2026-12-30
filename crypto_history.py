"""Rolling Coinbase minute archive. Overlap recent requests, never invent skipped minutes."""
import journal
import json
import live_bars
import math
import sqlite3  # Shared module, also used by SQLite recovery tests.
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


class UnverifiedEmpty(ValueError):
    pass


def ingest(db,product,start,end,*,historical=False):
    if product not in PRODUCTS or start%60 or end%60 or not 0<end-start<=CHUNK:
        raise ValueError('invalid request')
    data = fetch(product,start,end)
    if not isinstance(data,list) or len(data)>300:
        raise ValueError('unexpected response')
    rows = []
    seen = set()
    for stamp,low,high,opening,close,volume in data:
        if type(stamp) not in (int,float) or not math.isfinite(stamp) or stamp%60:
            raise ValueError('invalid candle timestamp')
        if not start<=stamp<end:
            continue
        if (stamp in seen or not all(type(x) in (int,float) and math.isfinite(x)
                                     for x in (low,high,opening,close,volume))
                or not 0<low<=min(opening,close)<=max(opening,close)<=high or volume<0):
            raise ValueError('invalid OHLCV')
        seen.add(stamp)
        rows.append((int(stamp),product,opening,high,low,close,volume))
    if not rows:
        # A quiet market is only classified when every requested minute was
        # observed by the independent match/heartbeat audit. Never create a bar.
        if not historical and not data:
            quiet = db.execute('''SELECT count(*) FROM minute_audit WHERE product=?
                AND stamp>=? AND stamp<? AND status='empty' ''',(product,start,end)).fetchone()[0]
            if quiet == (end-start)//60:
                return 0
        raise UnverifiedEmpty('unverified empty candle response')
    with db:
        db.executemany('INSERT INTO crypto_minutes VALUES(?,?,?,?,?,?,?) ON CONFLICT DO NOTHING',rows)
        if not historical:
            received = time.time()
            db.executemany('''INSERT INTO rest_observations VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(stamp,product) DO UPDATE SET o=excluded.o,h=excluded.h,
                l=excluded.l,c=excluded.c,v=excluded.v,received=excluded.received
                WHERE (rest_observations.o,rest_observations.h,rest_observations.l,
                       rest_observations.c,rest_observations.v) <>
                      (excluded.o,excluded.h,excluded.l,excluded.c,excluded.v)''',
                [(*row,received) for row in rows])
            live_bars.reconcile(db,rows,received)
        if historical:
            db.execute('INSERT INTO backfill VALUES(?,?) ON CONFLICT(product) DO UPDATE SET before=excluded.before',(product,start))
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
        db.execute('DELETE FROM rest_observations WHERE stamp<?',(now-7*DAY,))
        db.execute('DELETE FROM minute_audit WHERE stamp<?',(now-7*DAY,))
        db.execute('DELETE FROM crypto_minutes WHERE stamp<?',(now-90*DAY,))


def archive(path, beat=None):
    db = journal.connect(path)
    init_crypto(db)
    if beat is None:
        beat = {}
    recent = {}
    # Sweep older audit gaps in bounded 4h slices, independent of the 30d cursor.
    sweep = {}
    cleaned = 0
    while True:
        now = int(time.time())
        end = (now-3)//60*60
        for product in PRODUCTS:
            try:
                wide = now-recent.get(product,0)>=300
                if wide:
                    try:
                        count = ingest(db,product,end-CHUNK,end)
                        print('Coinbase',product,'closed minutes',count,'of 240',flush=True)
                    except UnverifiedEmpty:
                        # A restart leaves an unaudited partial minute in the wider
                        # window. Verify the latest three minutes separately.
                        print('Archive unverified overlap',product,end,flush=True)
                        time.sleep(1)
                        count = ingest(db,product,end-3*60,end)
                    recent[product] = now
                else:
                    count = ingest(db,product,end-3*60,end)
                beat[product] = int(time.time())
                if not count:
                    print('Coinbase',product,'audited no trades',end,flush=True)
                time.sleep(1)
                backfill(db,product,end)
                if wide:
                    cursor = sweep.get(product,end-CHUNK)
                    if cursor <= end-7*DAY:
                        cursor = end-CHUNK
                    sweep[product] = cursor-CHUNK
                    if db.execute('''SELECT 1 FROM minute_audit WHERE product=? AND status='gap'
                            AND stamp>=? AND stamp<? LIMIT 1''',(product,cursor-CHUNK,cursor)).fetchone():
                        time.sleep(1)
                        ingest(db,product,cursor-CHUNK,cursor)
            except Exception as exc:
                print('Archive retry',product,type(exc).__name__,getattr(exc,'sqlite_errorname',getattr(exc,'code','')),flush=True)
            time.sleep(1)
        if now-cleaned>=3600:
            try:
                cleanup(db, now)
                cleaned = now
                beat.pop('cleanup_error',None)
            except journal.ERRORS as exc:
                # Leave cleaned unchanged so the next cycle retries retention.
                beat['cleanup_error'] = getattr(exc,'sqlite_errorname',type(exc).__name__)
                print('Archive cleanup retry',beat['cleanup_error'],flush=True)
        beat['at'] = int(time.time())
        time.sleep(max(1, end+63-time.time()))
