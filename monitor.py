"""Collect closed morning candles. Only data endpoints, never broker orders."""
import json
import os
from pathlib import Path
from contextlib import closing
import sqlite3
import time
from datetime import datetime, timezone
from decimal import Decimal as D
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlencode

from core_data import Bar, complete, start
from forward import VERSION, analyze
from sessions import NY

SYMBOLS = ('BTC','QQQ','SPY','SPCX')


class Direct(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def init(db):
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, payload TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS notes (id TEXT, stamp INTEGER, body TEXT)')
        db.execute('''CREATE TABLE IF NOT EXISTS bar_log (
            seq INTEGER PRIMARY KEY, id TEXT, minute INTEGER, received INTEGER, data TEXT)''')
        db.execute('CREATE INDEX IF NOT EXISTS by_session ON bar_log(id,seq)')
        db.execute('''CREATE TABLE IF NOT EXISTS events (
            seq INTEGER PRIMARY KEY, id TEXT, received INTEGER, kind TEXT, payload TEXT)''')


def fetch(symbol, first, end):
    def iso(t):
        return datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    params = dict(start=iso(first), end=iso(end-1))
    headers = {'User-Agent':'LiquidityBot/1.0'}
    if symbol == 'BTC':
        url = 'https://api.exchange.coinbase.com/products/BTC-USD/candles'
        params.update(granularity=60)
    else:
        if symbol not in SYMBOLS:
            raise ValueError('symbol')
        url = 'https://data.alpaca.markets/v2/stocks/'+symbol+'/bars'
        params.update(timeframe='1Min', feed='iex', adjustment='raw', limit=150)
        headers.update({'APCA-API-KEY-ID':os.environ['APCA_PAPER_KEY'],
                        'APCA-API-SECRET-KEY':os.environ['APCA_PAPER_SECRET']})
    req = Request(url+'?'+urlencode(params),headers=headers)
    with build_opener(Direct).open(req,timeout=10) as response:
        data = json.load(response,parse_float=D)
    if symbol == 'BTC':
        # Coinbase has no minute VWAP. Use typical price only for the BTC proxy.
        return sorted(Bar(t,D(o),D(h),D(l),D(c),D(v),D(v)*(D(h)+D(l)+D(c))/3)
                      for t,l,h,o,c,v in data if first <= t < end)
    if data.get('symbol') != symbol or data.get('next_page_token'):
        raise ValueError('unexpected response')
    return [Bar(int(datetime.fromisoformat(b['t'].replace('Z','+00:00')).timestamp()),
                *(D(b[k]) for k in ('o','h','l','c','v')), D(b['v'])*D(b['vw']))
            for b in data.get('bars') or []]


def first_seen(db, key, prefix, received):
    """Freeze initial inputs. Retain revisions including turnover for review."""
    first, latest = {}, {}
    for i, raw in db.execute('SELECT minute,data FROM bar_log WHERE id=? ORDER BY seq',(key,)):
        first.setdefault(i,raw)
        latest[i] = raw
    if len(prefix)<len(first):
        raise ValueError('shortened data prefix')
    frozen, changes = [], []
    for i,b in enumerate(prefix):
        if i not in latest or tuple(map(D,json.loads(latest[i]))) != b[1:]:
            db.execute('INSERT INTO bar_log(id,minute,received,data) VALUES (?,?,?,?)',
                       (key,i,received,json.dumps([str(x) for x in b[1:]])))
            if i in latest:
                changes.append(i)
        frozen.append(Bar(b.stamp,*map(D,json.loads(first[i]))) if i in first else b)
    return frozen, changes


def event(db,key,received,kind,value):
    db.execute('INSERT INTO events(id,received,kind,payload) VALUES (?,?,?,?)',
               (key,received,kind,json.dumps(value)))


def capture(db,symbol,day,count,*,received=None):
    origin = start(day)
    if symbol not in SYMBOLS or not 1<=count<=150:
        raise ValueError('invalid session')
    bars = fetch(symbol,origin,origin+60*count)
    received = int(time.time()) if received is None else received
    offsets = [b.stamp-origin for b in bars]
    if (received < origin+60*count or offsets != sorted(set(offsets)) or
            any(t%60 or not 0 <= t < count*60 for t in offsets)):
        raise ValueError('invalid minute sequence')
    prefix = []
    for bar in bars:
        if bar.stamp != origin+60*len(prefix):
            break
        prefix.append(bar)
    if prefix and not complete(prefix,day,required=len(prefix)):
        raise ValueError('invalid candle')
    key = str(day)+' '+symbol
    with db:
        db.execute('BEGIN IMMEDIATE')
        sessions = {k:json.loads(v) for k,v in db.execute(
            'SELECT id,payload FROM sessions WHERE id LIKE ?', (str(day)+' %',))}
        old = sessions.get(key)
        if old and old.get('version')!=VERSION:
            event(db,key,received,'legacy',old)
            old = None
        frozen, changes = first_seen(db,key,prefix,received)
        if not frozen:
            row = dict(symbol=symbol, day=str(day), version=VERSION, candles=[],checks=[],
                       missing=count,state='Opening candle unavailable · no evaluation')
        else:
            row = analyze(day,symbol,frozen,count,received=received,previous=old,
                          peers=sessions.values())
        if changes:
            event(db,key,received,'revision',dict(minutes=changes,version=VERSION))
        row.update(absent=count-len(bars),excluded=len(bars)-len(frozen),updated=received,
                   revisions=(old or {}).get('revisions',0)+len(changes))
        if not old or any(old.get(k)!=row.get(k) for k in ('state','checks','order','exit')):
            event(db,key,received,'decision',{k:v for k,v in row.items() if k!='candles'})
        db.execute('''INSERT INTO sessions VALUES (?,?)
                      ON CONFLICT(id) DO UPDATE SET payload=excluded.payload''',(key,json.dumps(row)))
    return (f"{len(frozen)}/{count} usable · {row['absent']} absent · "
            f"{row['excluded']} excluded · {row['state']}")


def snapshot(db, directory, day):
    """One verified local recovery point per day. Never overwrite the active journal."""
    directory = Path(directory)
    directory.mkdir(exist_ok=True)
    target = directory / f'journal-{day}.sqlite'
    if target.exists():
        return target
    temp = target.with_suffix('.partial')
    try:
        temp.unlink(missing_ok=True)
        with closing(sqlite3.connect(temp)) as copy:
            db.backup(copy)
            if copy.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
                raise sqlite3.DatabaseError('journal check failed')
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    for old in sorted(directory.glob('journal-????-??-??.sqlite'))[:-2]:
        old.unlink()
    return target


def readiness(status, rows, heartbeat, now):
    """Ingestion checks are separate from process liveness."""
    day = now.date()
    count = min(150,(int(now.timestamp())-start(day)-10)//60)
    problems = []
    if now.timestamp()-heartbeat>180:
        problems.append('Collector heartbeat stale')
    if status.get('Backup','').startswith('Failed'):
        problems.append('Local snapshot failed')
    for symbol in SYMBOLS:
        if symbol!='BTC' and day.weekday()>=5:
            continue
        message = status.get(symbol, '')
        if message.startswith(('Missing ', 'Collection failed')):
            problems.append(symbol+' · '+message)
            continue
        if count<=0:
            continue
        row = rows.get(str(day)+' '+symbol)
        if not row or not row['candles']:
            problems.append(symbol+' · no accepted candles')
        elif (row.get('missing') or len(row['candles'])<count-2 or
              (count==150 and now.timestamp()>=start(day)+9300 and len(row['candles'])<150)):
            problems.append(symbol+' · incomplete or stale data')
    return dict(ready=not problems, problems=problems, heartbeat=heartbeat)


def collect(path,status,heartbeat):
    db = sqlite3.connect(path)
    done = {}
    last_error = {}
    backed_up = None
    while True:
        now = datetime.now(NY)
        day = now.date()
        count = min(150,(int(now.timestamp())-start(day)-10)//60)
        for symbol in SYMBOLS:
            missing = [k for k in ('APCA_PAPER_KEY','APCA_PAPER_SECRET')
                       if not os.getenv(k,'').strip()]
            if symbol != 'BTC' and missing:
                status[symbol] = 'Missing ' + ', '.join(missing)
                if symbol=='QQQ' and last_error.get('keys')!=missing:
                    print('IEX disabled:', status[symbol], flush=True)
                    last_error['keys'] = missing
                continue
            if count<1 or (symbol!='BTC' and day.weekday()>=5):
                status[symbol] = 'Outside session'
                continue
            # Retry the final morning snapshot once after five minutes.
            batch = (day,count,count==150 and now.timestamp()>=start(day)+9300)
            if done.get(symbol)==batch or time.monotonic()<last_error.get(symbol,0):
                continue
            try:
                status[symbol] = capture(db,symbol,day,count)
                done[symbol] = batch
                print(symbol,day,status[symbol],flush=True)
            except Exception as exc:
                code = getattr(exc,'code',None)
                if code in (401,403,429) or count==150:
                    last_error[symbol] = time.monotonic()+300
                status[symbol] = 'Collection failed · '+(f'HTTP {code}' if code else type(exc).__name__)
                print(symbol,status[symbol],getattr(exc,'code',''),flush=True)
        heartbeat['at'] = int(time.time())
        if now.timestamp() >= start(day)+9300 and backed_up!=day:
            try:
                snapshot(db, Path(path).parent/'shadow-recovery', day)
                status['Backup'] = 'Local snapshot verified · '+str(day)
                print(status['Backup'],flush=True)
                backed_up = day
            except (OSError,sqlite3.Error) as exc:
                status['Backup'] = 'Failed · '+type(exc).__name__
                print(status['Backup'],flush=True)
        time.sleep(60)
