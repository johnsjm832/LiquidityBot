"""Collect closed morning candles. Only data endpoints, never broker orders."""
import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from decimal import Decimal as D
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlencode

from adaptive import simulate, choose, WINDOWS
from core_data import Bar, complete, start
from engine import Policy
from experiment import outcome
from sessions import NY

SYMBOLS = ('BTC','QQQ','SPY','SPCX')


class Direct(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def init(db):
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, payload TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS notes (id TEXT, stamp INTEGER, body TEXT)')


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


def analyze(day, symbol, bars, expected):
    n = len(bars)
    if not (n and n <= expected and complete(bars,day,required=n)):
        raise ValueError('invalid or missing minute')
    row = dict(symbol=symbol,day=str(day),candles=[[float(x) for x in b[1:6]] for b in bars],
               state='Opening range forming' if n<30 else 'No setup',checks=[])
    if symbol == 'SPCX':
        row.update(state='Observation only')
    else:
        seen, trades, skipped = simulate(day,symbol,bars,Policy())
        for i in WINDOWS:
            if i>n:
                break
            pick = choose(symbol,bars[:i])
            row['checks'].append([i,pick[0] if pick else 'Pass'])
            if pick:
                break
        if seen:
            name, i, side = seen[0]
            row.update(setup=name,minute=i,state='Short disabled' if side<0 else 'Awaiting entry candle')
            if side>0 and n>i:
                signal = choose(symbol,bars[:i])[1]
                entry = bars[i].opening
                row.update(state='Awaiting full simulation window',
                           levels=[float(entry),float(entry-signal.distance),
                                   float(entry+signal.distance*signal.reward)])
                if trades:
                    t, = trades
                    row.update(state=t['reason'],net=round(float(outcome(t)),3),
                               exit=[(t['exit_bar']-start(day))//60,float(t['price'])])
                elif 'incomplete_horizon' not in skipped:
                    row.update(state=', '.join(skipped) or 'Skipped')
                    row.pop('levels')
    row['missing'] = expected-n
    return row


def capture(db,symbol,day,count):
    first = start(day)
    bars = fetch(symbol,first,first+60*count)
    offsets = [b.stamp-first for b in bars]
    if (offsets != sorted(set(offsets)) or
            any(t%60 or not 0 <= t < count*60 for t in offsets)):
        raise ValueError('invalid minute sequence')
    prefix = []
    for bar in bars:
        if bar.stamp != first+60*len(prefix):
            break
        prefix.append(bar)
    if not prefix:
        return 'Opening candle unavailable · no evaluation'
    row = analyze(day,symbol,prefix,count)
    row['absent'] = count-len(bars)
    row['excluded'] = len(bars)-len(prefix)
    if row['missing'] and symbol != 'SPCX':
        if 'setup' not in row and len(prefix)<max(WINDOWS):
            row['state'] = 'Incomplete evaluation · data gap'
        elif row['state'].startswith('Awaiting'):
            row['state'] = 'Unresolved signal · data gap'
    row['updated'] = int(time.time())
    key = str(day)+' '+symbol
    with db:
        old = db.execute('SELECT payload FROM sessions WHERE id=?',(key,)).fetchone()
        if old and json.loads(old[0])['candles'] != row['candles'][:len(json.loads(old[0])['candles'])]:
            raise ValueError('provider revision')
        db.execute('INSERT OR REPLACE INTO sessions VALUES (?,?)',(key,json.dumps(row)))
    return (f"{len(prefix)}/{count} usable · {row['absent']} absent · "
            f"{row['excluded']} excluded · {row['state']}")


def collect(path,status):
    db = sqlite3.connect(path)
    done = {}
    last_error = {}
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
        time.sleep(60)
