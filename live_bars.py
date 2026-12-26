"""Coinbase match aggregation and short-lived execution quotes."""
import json
import math
from datetime import datetime
from threading import Event

wake = Event()


def init_live(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS fast_quotes(
      received REAL, product TEXT, exchange REAL, bid REAL, ask REAL,
      PRIMARY KEY(received,product)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS minute_audit(
      stamp INTEGER, product TEXT, received REAL, exchange REAL, delay REAL,
      status TEXT, original TEXT, PRIMARY KEY(stamp,product)) WITHOUT ROWID;
    """)


class Matches:
    """A new socket cannot certify the partial minute during which it joined."""
    def __init__(self, product, now):
        self.product = product
        self.begin = int(now//60)*60+60
        self.last = None
        self.candles = {}
        self.bad = set()
        self.last_time = now

    def receive(self, db, msg, now):
        kind = msg.get('type')
        if kind not in ('match','last_match','heartbeat'):
            return
        dt = datetime.fromisoformat(msg['time'].replace('Z','+00:00'))
        if dt.tzinfo is None or dt.timestamp()>now+2:
            raise ValueError('trade clock')
        stamp = dt.timestamp()
        minute = int(stamp//60)*60
        tid = int(msg['last_trade_id' if kind=='heartbeat' else 'trade_id'])
        if kind=='last_match':
            if self.last is None:
                self.last = tid
            return
        if kind=='match':
            if self.last is not None and tid<=self.last:
                return
            price, size = float(msg['price']), float(msg['size'])
            if not all(math.isfinite(x) and x>0 for x in (price,size)):
                raise ValueError('trade data')
            if self.last is None or tid!=self.last+1 or stamp<self.last_time:
                self.bad.update(range(self.begin, max(minute,int(self.last_time//60)*60)+1,60))
            self.last, self.last_time = tid, stamp
            if minute>=self.begin:
                b = self.candles.setdefault(minute,[price,price,price,price,0.0])
                b[1], b[2], b[3], b[4] = max(b[1],price),min(b[2],price),price,b[4]+size
            return

        if self.last is None:
            self.last = tid
            self.bad.add(minute)
        if tid>self.last:
            # Unseen matches may belong to either side of a boundary.
            self.bad.update(range(self.begin,minute+1,60))
            self.last = tid
        if tid<self.last or minute>now:
            return
        while self.begin<minute:
            t = self.begin
            self.begin += 60
            b = self.candles.pop(t,None)
            status = 'gap' if t in self.bad else 'stream' if b else 'empty'
            self.bad = {x for x in self.bad if x>t}
            with db:
                if status=='stream':
                    db.execute('INSERT OR IGNORE INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',
                               (t,self.product,*b))
                db.execute('INSERT OR IGNORE INTO minute_audit VALUES(?,?,?,?,?,?,?)',
                           (t,self.product,now,stamp,now-t-60,status,json.dumps(b)))
            print('Close',self.product,status,'ms',round(1000*(now-t-60)),flush=True)
            wake.set()


def flush(db, batch, now, clean=False):
    with db:
        db.executemany('INSERT OR IGNORE INTO fast_quotes VALUES(?,?,?,?,?)',batch)
        if clean:
            db.execute('DELETE FROM fast_quotes WHERE received<?',(now-120,))
    batch.clear()


def reconcile(db, rows):
    for t,product,*bar in rows:
        check = db.execute("""SELECT status,original FROM minute_audit
            WHERE stamp=? AND product=? AND status IN ('stream','gap','empty')""",
                           (t,product)).fetchone()
        if not check:
            continue
        status, raw = check
        same = status=='stream' and all(math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-10)
                                        for a,b in zip(json.loads(raw),bar))
        if not same:
            db.execute('INSERT OR REPLACE INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',(t,product,*bar))
        db.execute('UPDATE minute_audit SET status=? WHERE stamp=? AND product=?',
                   ('confirmed' if same else 'corrected' if status=='stream' else 'repaired',t,product))
