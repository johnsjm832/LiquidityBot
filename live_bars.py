"""Coinbase match aggregation and short-lived execution quotes."""
import json
import math
import time
from datetime import datetime
from threading import Event

wake = Event()
SKEW = 2
SETTLE = 600
FRESH = f'received-exchange BETWEEN {-SKEW} AND 5'
INSERT_TICK = 'INSERT OR IGNORE INTO fast_ticks VALUES(?,?,?,?,?,?)'


def init_live(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS fast_quotes(
      received REAL, product TEXT, exchange REAL, bid REAL, ask REAL,
      PRIMARY KEY(received,product)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS fast_ticks(
      received REAL, product TEXT, exchange REAL, bid REAL, ask REAL, sequence INTEGER,
      PRIMARY KEY(received,product,sequence)) WITHOUT ROWID;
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
        if dt.tzinfo is None or dt.timestamp()>now+SKEW:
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
                inserted = db.execute('INSERT OR IGNORE INTO minute_audit VALUES(?,?,?,?,?,?,?)',
                    (t,self.product,now,stamp,now-t-60,status,json.dumps(b))).rowcount
                if inserted and status=='stream':
                    # REST may have won the race to publish this minute.
                    db.execute('INSERT OR REPLACE INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',
                               (t,self.product,*b))
                elif inserted and db.execute("""SELECT 1 FROM crypto_minutes
                        WHERE stamp=? AND product=? AND v>0""",(t,self.product)).fetchone():
                    db.execute("UPDATE minute_audit SET status='repaired' WHERE stamp=? AND product=?",
                               (t,self.product))
            print('Close',self.product,status,'ms',round(1000*(now-t-60)),flush=True)
            wake.set()


def flush(db, batch, now, clean=False):
    with db:
        db.executemany(INSERT_TICK,batch)
        if clean:
            db.execute('DELETE FROM fast_ticks WHERE received<?',(now-120,))
            db.execute('DELETE FROM fast_quotes WHERE received<?',(now-120,))
    batch.clear()


def quote_rows(db, pair, start, now, sequence=None):
    """Order by receipt and break ties with sequence. Deduplicate the five-second sample."""
    # The old hot buffer has no sequence. Use the matching sample when available.
    return db.execute(f"""
        SELECT received,exchange,bid,ask,sequence FROM fast_ticks
        WHERE received>=:start AND received<=:now AND product=:pair AND {FRESH}
          AND (received>:start OR sequence>:seq)
        UNION SELECT received,exchange,bid,ask,sequence FROM crypto_quotes
        WHERE bucket BETWEEN :bucket AND :now AND product=:pair AND {FRESH}
          AND received>=:start AND received<=:now AND (received>:start OR sequence>:seq)
        UNION SELECT received,exchange,bid,ask,NULL FROM fast_quotes f
        WHERE received>:start AND received<=:now AND product=:pair AND {FRESH}
          AND NOT EXISTS (SELECT 1 FROM crypto_quotes c
              WHERE c.bucket=CAST(f.received/5 AS INTEGER)*5 AND c.product=f.product
              AND c.received=f.received)
        ORDER BY received,sequence""",
        dict(start=start,now=now,bucket=int(start)//5*5,pair=pair,seq=sequence))


def advances(row, stamp, exchange, sequence):
    """A higher sequence can share or precede the previous exchange timestamp."""
    previous = row.get('sequence')
    if stamp < row['last']:
        return False
    if sequence is not None and previous is not None:
        return sequence > previous
    # No reliable tie-breaker across an unsequenced legacy boundary.
    return stamp > row['last'] and (sequence is not None or exchange > row['exchange'])


def reconcile(db, rows, now=None):
    """Refresh overlapping REST windows without changing the original stream evidence."""
    now = time.time() if now is None else now
    for t,product,*bar in rows:
        if bar[-1] <= 0:
            continue
        check = db.execute("""SELECT status,original,o,h,l,c,v FROM minute_audit
            LEFT JOIN crypto_minutes USING(stamp,product) WHERE stamp=? AND product=?""",
            (t,product)).fetchone()
        if not check:
            continue
        status, raw, *stored = check
        if status in ('stream','confirmed','corrected'):
            original = json.loads(raw)
            same = all(math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-10)
                       for a,b in zip(original,bar))
            if now < t+60+SETTLE and not same:
                bar, resolved = original, 'stream'
            else:
                resolved = 'confirmed' if same else 'corrected'
        else:
            # A usable gap repair is available immediately and remains revisable.
            resolved = 'repaired'
        if stored != bar:
            db.execute('INSERT OR REPLACE INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',(t,product,*bar))
        if resolved != status:
            db.execute('UPDATE minute_audit SET status=? WHERE stamp=? AND product=?',
                       (resolved,t,product))
