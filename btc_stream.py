"""Public Coinbase Exchange ticker. Isolated from candle decisions and broker access."""
import json
import math
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from threading import Lock

from sessions import NY

URL = 'wss://ws-feed.exchange.coinbase.com'
SUBSCRIBE = json.dumps(dict(type='subscribe', product_ids=['BTC-USD'],
                            channels=['ticker','heartbeat']))
MAX_AGE = 15


class Ticker:
    def __init__(self):
        self.lock = Lock()
        self.latest = None
        self.last_seq = -1
        self.count = 0

    def accept(self, msg, now):
        if msg.get('type') == 'error':
            raise ConnectionError('subscription rejected')
        if msg.get('type') != 'ticker' or msg.get('product_id') != 'BTC-USD':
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


def record(db,tick):
    local = datetime.fromtimestamp(tick['exchange'],NY)
    if 570 <= local.hour*60+local.minute < 720:
        with db:
            db.execute('INSERT OR IGNORE INTO btc_samples VALUES(?,?,?,?,?,?,?,?)',
                       (int(tick['received']),tick['sequence'],tick['exchange'],tick['received'],
                        tick['price'],tick['size'],tick['bid'],tick['ask']))


def stream(path, ticker):
    from websockets.sync.client import connect
    delay = 1
    last_sample = last_report = 0
    while True:
        try:
            with closing(sqlite3.connect(path)) as db:
                with db:
                    db.execute('''CREATE TABLE IF NOT EXISTS btc_samples (
                        second INTEGER PRIMARY KEY, sequence INTEGER, exchange REAL,
                        received REAL, price REAL, size REAL, bid REAL, ask REAL)''')
                    db.execute('DELETE FROM btc_samples WHERE second < ?', (time.time()-7*86400,))
                with connect(URL,open_timeout=10,close_timeout=3) as ws:
                    ws.send(SUBSCRIBE)
                    started = last_good = time.monotonic()
                    while True:
                        msg = json.loads(ws.recv(timeout=10))
                        now = time.time()
                        tick = ticker.accept(msg,now)
                        if not tick:
                            if time.monotonic()-last_good > 60:
                                raise TimeoutError('ticker quiet')
                            continue
                        last_good = time.monotonic()
                        if last_good-started>30:
                            delay = 1
                        if int(now)!=last_sample:
                            record(db,tick)
                            last_sample = int(now)
                        if now-last_report>=300:
                            print('Coinbase BTC-USD ticker active',ticker.count,
                                  'spread',tick['spread'],'age_ms',round((now-tick['exchange'])*1000),
                                  flush=True)
                            with db:
                                db.execute('DELETE FROM btc_samples WHERE second < ?', (now-7*86400,))
                            last_report = now
        except Exception as exc:
            ticker.disconnect()
            print('Coinbase ticker retry',type(exc).__name__,delay,flush=True)
            time.sleep(delay)
            delay = min(60,2*delay)
