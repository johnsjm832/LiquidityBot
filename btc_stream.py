"""Public Coinbase Exchange ticker. Isolated from candle decisions and broker access."""
import json
import math
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from threading import Lock


URL = 'wss://ws-feed.exchange.coinbase.com'
PRODUCTS = ('BTC-USD','ETH-USD','SOL-USD','TAO-USD')
SUBSCRIBE = json.dumps(dict(type='subscribe', product_ids=PRODUCTS,
                            channels=['ticker','heartbeat']))
MAX_AGE = 15


class Ticker:
    def __init__(self, product='BTC-USD'):
        self.product = product
        self.lock = Lock()
        self.latest = None
        self.last_seq = -1
        self.count = 0

    def accept(self, msg, now):
        if msg.get('type') == 'error':
            raise ConnectionError('subscription rejected')
        if msg.get('type') != 'ticker' or msg.get('product_id') != self.product:
            return None
        try:
            stamp = datetime.fromisoformat(msg['time'].replace('Z','+00:00'))
            seq = int(msg['sequence'])
            price,bid,ask,size = (float(msg[k]) for k in ('price','best_bid','best_ask','last_size'))
            if (stamp.tzinfo is None or not -2 <= now-stamp.timestamp() <= MAX_AGE
                    or bid > ask or not all(math.isfinite(v) and v>0 for v in (price,bid,ask,size))):
                return None
        except (TypeError,ValueError,KeyError,OverflowError,AttributeError):
            return None
        tick = dict(sequence=seq,exchange=stamp.timestamp(),received=now,price=price,
                    size=size,bid=bid,ask=ask,spread=round(ask-bid,8))
        with self.lock:
            if seq <= self.last_seq:
                return None
            self.latest = tick
            self.last_seq = seq
            self.count += 1
        return tick

    def snapshot(self, now):
        with self.lock:
            tick = self.latest
            live = bool(tick and -2 <= now-tick['exchange'] <= MAX_AGE)
            return dict(live=live,tick=tick if live else None,count=self.count)

    def disconnect(self):
        with self.lock:
            self.latest = None


def init_crypto(db):
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS crypto_quotes (
            bucket INTEGER, product TEXT, sequence INTEGER, exchange REAL,
            received REAL, price REAL, size REAL, bid REAL, ask REAL,
            PRIMARY KEY(bucket,product)) WITHOUT ROWID''')
        db.execute('''CREATE TABLE IF NOT EXISTS crypto_minutes (
            stamp INTEGER, product TEXT, o REAL,h REAL,l REAL,c REAL,v REAL,
            PRIMARY KEY(stamp,product)) WITHOUT ROWID''')
        db.execute('''CREATE TABLE IF NOT EXISTS backfill (
            product TEXT PRIMARY KEY, before INTEGER)''')


def record(db,product,tick):
    bucket = int(tick['received'])//5*5
    with db:
        db.execute('INSERT OR IGNORE INTO crypto_quotes VALUES(?,?,?,?,?,?,?,?,?)',
                   (bucket,product,tick['sequence'],tick['exchange'],tick['received'],
                    tick['price'],tick['size'],tick['bid'],tick['ask']))


def stream(path, tickers):
    from websockets.sync.client import connect
    delay = 1
    last_sample, last_report = {}, {}
    while True:
        try:
            with closing(sqlite3.connect(path)) as db:
                init_crypto(db)
                with connect(URL,open_timeout=10,close_timeout=3) as ws:
                    # Keep exit quotes only while a legacy ZEC position remains.
                    legacy = Ticker('ZEC-USD')
                    def draining():
                        return (db.execute("SELECT 1 FROM sqlite_master WHERE name='paper18'").fetchone()
                                and db.execute("SELECT 1 FROM paper18 WHERE pair='ZEC-USD' AND state='open'").fetchone())
                    drain = bool(draining())
                    ws.send(json.dumps(dict(type='subscribe', product_ids=[*PRODUCTS,'ZEC-USD'],
                                            channels=['ticker','heartbeat'])) if drain else SUBSCRIBE)
                    started = last_good = time.monotonic()
                    beats = dict.fromkeys(PRODUCTS,started)
                    while True:
                        msg = json.loads(ws.recv(timeout=10))
                        now = time.time()
                        product = msg.get('product_id')
                        if msg.get('type') == 'error':
                            raise ConnectionError('subscription rejected')
                        if product in beats and msg.get('type')=='heartbeat':
                            beats[product] = time.monotonic()
                        if time.monotonic()-min(min(beats.values()),last_good)>60:
                            raise TimeoutError('stream silent')
                        if drain and product=='ZEC-USD':
                            if not draining():
                                ws.send(json.dumps(dict(type='unsubscribe',product_ids=[product],
                                                        channels=['ticker','heartbeat'])))
                                drain = False
                                continue
                            ticker = legacy
                        elif product in tickers:
                            ticker = tickers[product]
                        else:
                            continue
                        tick = ticker.accept(msg,now)
                        if not tick:
                            continue
                        last_good = time.monotonic()
                        if last_good-started>30:
                            delay = 1
                        bucket = int(now)//5
                        if bucket!=last_sample.get(product):
                            record(db,product,tick)
                            last_sample[product] = bucket
                        if now-last_report.get(product,0)>=300:
                            print('Coinbase',product,'ticker active',ticker.count,
                                  'spread',tick['spread'],'age_ms',round((now-tick['exchange'])*1000),
                                  flush=True)
                            last_report[product] = now
        except Exception as exc:
            for ticker in tickers.values():
                ticker.disconnect()
            print('Coinbase ticker retry',type(exc).__name__,delay,flush=True)
            time.sleep(delay)
            delay = min(60,2*delay)
