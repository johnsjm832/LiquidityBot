"""QQQ shadow journal. GET only. Store private inputs locally."""
import argparse
import json
import os
from datetime import date, datetime, timezone
from decimal import Decimal as D
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler

from adaptive import simulate
from core_data import Bar, start
from engine import Policy, execute_day
from strategies import context, contextual


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(day):
    def get(url):
        req = Request(url, headers={'APCA-API-KEY-ID':os.environ['APCA_PAPER_KEY'],
                                    'APCA-API-SECRET-KEY':os.environ['APCA_PAPER_SECRET']})
        with build_opener(NoRedirect).open(req, timeout=15) as response:
            return json.load(response)
    paper = 'https://paper-api.alpaca.markets/v2/'
    account = get(paper+'account')
    orders = get(paper+'orders?status=open&symbols=QQQ')
    positions = get(paper+'positions')
    print('Current paper snapshot', account['status'], 'blocked', account['trading_blocked'],
          'open QQQ orders', len(orders), 'QQQ position', any(p['symbol']=='QQQ' for p in positions))
    first = start(day)
    if datetime.now(timezone.utc).timestamp() < first+9000:
        raise ValueError('Run after noon New York')
    def iso(ts):
        return datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    raw = get('https://data.alpaca.markets/v2/stocks/QQQ/bars?timeframe=1Min&feed=iex'
              f'&adjustment=raw&start={iso(first)}&end={iso(first+8999)}&limit=150')
    if raw.get('next_page_token') or raw.get('symbol') != 'QQQ' or not raw.get('bars'):
        raise ValueError('missing or unexpected data')
    return dict(bars=raw['bars'])


def record(day, raw):
    bars = []
    for b in raw['bars']:
        stamp = datetime.fromisoformat(b['t'].replace('Z','+00:00'))
        if stamp.tzinfo is None or stamp.second or stamp.microsecond:
            raise ValueError('invalid minute')
        if stamp.timestamp() != start(day)+60*len(bars):
            break
        o,h,l,c,v,vw = (D(str(b[k])) for k in ('o','h','l','c','v','vw'))
        bars.append(Bar(int(stamp.timestamp()),o,h,l,c,v,v*vw))
    policy = Policy()
    trades, rejected = execute_day(day, {'QQQ':bars}, contextual, policy, policy.capital)
    seen, alternative, skipped = simulate(day, "QQQ", bars, policy)
    comparison = "No setup in available bars"
    if seen:
        name, minute, side = seen[0]
        status = "simulated" if alternative else ", ".join(skipped)
        comparison = f"{name} at +{minute}m ({status})"
    info = context('QQQ',bars[:30])
    reason = 'Missing opening data' if len(bars)<30 else 'Flat opening range'
    if info:
        reason = ('Signal · ' if info[1] else 'Pass · ') + info[2].replace('_',' ')
    if rejected:
        reason += ' · '+', '.join(rejected)
    row = dict(day=str(day),symbol='QQQ',split='IEX · historical',decision=reason,comparison=comparison,levels=[])
    if trades:
        t, = trades
        bars = bars[:1+(t['exit_bar']-start(day))//60]
        risk = t['entry']-t['stop']
        row.update(levels=[float(t[k]) for k in ('entry','target','stop','price')],
                   units=str(t['units']),reason=t['reason'],net=float(t['net']/(risk*t['units'])),
                   mfe=float((max(b.high for b in bars[30:])-t['entry'])/risk),
                   mae=float((min(b.low for b in bars[30:])-t['entry'])/risk))
    row['candles'] = [[float(x) for x in b[1:6]] for b in bars]
    return row


def render(folder, output):
    rows = []
    for path in sorted(folder.glob('????-??-??.json'),reverse=True):
        row = record(date.fromisoformat(path.stem),json.loads(path.read_text()))
        print(row['day'],row['decision'],row.get('net','—'), 'Adaptive:', row['comparison'])
        if row['candles']:
            rows.append(row)
    if not rows:
        raise ValueError('No chartable mornings')
    template = Path(__file__).with_name('review.html').read_text()
    html = template.replace('<option>SPY<option>BTC','').replace(' / &nbsp; 11',' / &nbsp; 14')
    html = html.replace('1 bp per ETF side or 7 bps per BTC side','1 bp per side').replace('No broker connection.', 'Selected examples only. Other means the trend condition failed.')
    html = html.replace('Trade replay','QQQ shadow review').replace('liquiditybot-11','liquiditybot-14')
    html = html.replace('Independent long simulations with real IEX equity and Binance BTCUSDT candles.',
        'QQQ only. IEX candles stop at the first gap, simulated exit or noon. No orders sent. Trend requires a close above the opening price and VWAP in the upper third of the range. Rising means higher volume in the final five minutes than in the preceding five.')
    output.parent.mkdir(exist_ok=True,parents=True)
    output.write_text(html.replace('/*TRADES*/[]',json.dumps(rows)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--capture',type=date.fromisoformat)
    day = parser.parse_args().capture
    folder = Path('data/shadow')
    if day:
        folder.mkdir(parents=True,exist_ok=True)
        path = folder / (day.isoformat()+'.json')
        if not path.exists():
            raw = fetch(day)
            record(day,raw)
            with path.open('x') as f:
                json.dump(raw,f)
    render(folder,Path('reports/LiquidityBot-Shadow.html'))
