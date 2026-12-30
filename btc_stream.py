"""Public Coinbase Exchange ticker. Isolated from candle decisions and broker access."""
import journal
import json
import live_bars
import math
import time
from contextlib import closing
from datetime import datetime
from threading import Lock


URL = 'wss://ws-feed.exchange.coinbase.com'
PRODUCTS = ('BTC-USD','ETH-USD','SOL-USD','TAO-USD','ZEC-USD')
SUBSCRIBE = json.dumps(dict(type='subscribe', product_ids=PRODUCTS,
                            channels=['ticker','heartbeat','matches']))
MAX_AGE = 15
# Tolerate a small clock skew when the server runs behind the exchange, so a fresh
# quote is not discarded (and an open position left unmanaged) over sub-second drift.
SKEW = live_bars.SKEW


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
            if (stamp.tzinfo is None or not 0<=seq<2**63 or not -SKEW <= now-stamp.timestamp() <= MAX_AGE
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
            live = bool(tick and -SKEW <= now-tick['exchange'] <= MAX_AGE)
            return dict(live=live,tick=tick if live else None,count=self.count)

    def disconnect(self):
        with self.lock:
            self.latest = None


def init_crypto(db):
    if isinstance(db, journal.Session):
        return
    live_bars.init_live(db)
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS crypto_quotes (
            bucket INTEGER, product TEXT, sequence INTEGER, exchange REAL,
            received REAL, price REAL, size REAL, bid REAL, ask REAL,
            PRIMARY KEY(bucket,product)) WITHOUT ROWID''')
        db.execute('''CREATE TABLE IF NOT EXISTS crypto_minutes (
            stamp INTEGER, product TEXT, o REAL,h REAL,l REAL,c REAL,v REAL,
            PRIMARY KEY(stamp,product)) WITHOUT ROWID''')
        db.execute('''CREATE TABLE IF NOT EXISTS kraken_shadow (
            stamp INTEGER, product TEXT, o REAL,h REAL,l REAL,c REAL,v REAL,
            received REAL, PRIMARY KEY(stamp,product)) WITHOUT ROWID''')
        db.execute('''CREATE TABLE IF NOT EXISTS rest_observations (
            stamp INTEGER, product TEXT, o REAL,h REAL,l REAL,c REAL,v REAL,
            received REAL, PRIMARY KEY(stamp,product)) WITHOUT ROWID''')
        db.execute('''CREATE TABLE IF NOT EXISTS backfill (
            product TEXT PRIMARY KEY, before INTEGER)''')


def record(db,product,tick,pending=None):
    """Commit prior ticks, the new quote and its five-second sample together."""
    bucket = int(tick['received'])//5*5
    with db:
        if pending:
            db.executemany(live_bars.INSERT_TICK,pending)
        db.execute(live_bars.INSERT_TICK,
                   (tick['received'], product, tick['exchange'], tick['bid'], tick['ask'], tick['sequence']))
        db.execute('INSERT INTO crypto_quotes VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING',
                   (bucket,product,tick['sequence'],tick['exchange'],tick['received'],
                    tick['price'],tick['size'],tick['bid'],tick['ask']))
    if pending:
        pending.clear()


def stream(path, tickers, heartbeats=None):
    from websockets.sync.client import connect
    delay = 1
    last_sample, last_report = {}, {}
    while True:
        try:
            with closing(journal.connect(path)) as db:
                init_crypto(db)
                with connect(URL,open_timeout=10,close_timeout=3) as ws:
                    ws.send(SUBSCRIBE)
                    feeds = {k:live_bars.Matches(k,time.time()) for k in tickers}
                    batch = []
                    flushed = cleaned = 0
                    started = last_good = time.monotonic()
                    beats = dict.fromkeys(PRODUCTS,started)
                    while True:
                        try:
                            msg = json.loads(ws.recv(timeout=10))
                        except Exception:
                            live_bars.flush(db,batch,time.time())
                            raise
                        now = time.time()
                        product = msg.get('product_id')
                        if msg.get('type') == 'error':
                            raise ConnectionError('subscription rejected')
                        if product in beats and msg.get('type')=='heartbeat':
                            beats[product] = time.monotonic()
                        if time.monotonic()-min(min(beats.values()),last_good)>60:
                            raise TimeoutError('stream silent')
                        if product not in tickers:
                            continue
                        feeds[product].receive(db,msg,now)
                        if heartbeats is not None and msg.get('type')=='heartbeat':
                            heartbeats[product] = now
                        if now-flushed>=.2 or len(batch)>=500:
                            clean = now-cleaned>=30
                            live_bars.flush(db,batch,now,clean)
                            flushed = now
                            if clean:
                                cleaned = now
                        ticker = tickers[product]
                        tick = ticker.accept(msg,now)
                        if not tick:
                            continue
                        last_good = time.monotonic()
                        if last_good-started>30:
                            delay = 1
                        bucket = int(now)//5
                        if bucket!=last_sample.get(product):
                            record(db,product,tick,batch)
                            last_sample[product] = bucket
                        else:
                            batch.append((now,product,tick['exchange'],tick['bid'],tick['ask'],tick['sequence']))
                        if now-last_report.get(product,0)>=300:
                            print('Coinbase',product,'ticker active',ticker.count,
                                  'spread',tick['spread'],'age_ms',round((now-tick['exchange'])*1000),
                                  flush=True)
                            last_report[product] = now
        except Exception as exc:
            for ticker in tickers.values():
                ticker.disconnect()
            print('Coinbase ticker retry',getattr(exc,'sqlite_errorname',type(exc).__name__),delay,flush=True)
            time.sleep(delay)
            delay = min(60,2*delay)
