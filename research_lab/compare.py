"""Compare setup filters on identical 15-minute windows. Run from the repo root."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import fmean
from typing import NamedTuple

from crypto_screen import START, SPLIT, END, BAR, DAY, bp, candles, opportunities, signals
from flex import reclaim

RULES = {'BTC-USD': ('sweep', 'retest'), 'ETH-USD': ('retest',),
         'SOL-USD': ('momentum',), 'TAO-USD': ('reclaim',),
         'ZEC-USD': ('sweep', 'momentum')}
TAO_DIGEST = 'a20a379859f00ddb813c10033515b6e46a63300efbbbc6737b0eca0f77694f4f'


class Event(NamedTuple):
    time: int
    rule: str
    keep: bool
    gross: float
    delayed: float


def expanding(bars):
    return bars[-1].h - bars[-1].l > fmean(b.h-b.l for b in bars[:-1])


def compare(data, pair, start, end):
    times = opportunities(data, start, end)
    events = []
    next_entry = start
    for t in times:
        if t < next_entry:
            continue
        bars = [data[t-i*BAR] for i in range(6, 0, -1)]
        flags = {'reclaim': reclaim(bars)} if pair == 'TAO-USD' else signals(bars)
        rule = next((r for r in RULES[pair] if flags[r]), None)
        if not rule:
            continue
        keep = pair != 'ZEC-USD' and expanding(bars)
        gross = bp(data[t].o, data[t+4*BAR].o)
        delayed = bp(data[t+BAR].o, data[t+5*BAR].o)
        events.append(Event(t, rule, keep, gross, delayed))
        next_entry = t+4*BAR

    def score(rows):
        if not events:
            return None
        # Both alternatives use the original denominator, including idle slots.
        def net(values, cost):
            return round(sum(v-cost for v in values)/len(events), 4)
        return dict(net20=net((e.gross for e in rows), 20),
                    net40=net((e.gross for e in rows), 40),
                    delayed20=net((e.delayed for e in rows), 20))

    def stats(rows):
        return dict(n=len(rows), days=len({row.time//DAY for row in rows}),
                    rules={r:sum(row.rule==r for row in rows) for r in RULES[pair]},
                    bp_per_opportunity=score(rows))

    return dict(eligible=len(times), excluded=max(0,(end-start)//BAR-11)-len(times),
                baseline=stats(events),
                challenger=None if pair=='ZEC-USD' else stats([e for e in events if e.keep]))


def run(root):
    pins = json.loads(Path(__file__).resolve().parents[1].joinpath(
        'crypto_screen_results.json').read_text())['sha256']
    pins['TAO-USD.csv'] = TAO_DIGEST
    result = {}
    for pair in RULES:
        path = root / (pair+'.csv')
        digest = sha256(path.read_bytes()).hexdigest()
        if digest != pins[path.name]:
            raise ValueError('Unexpected candle file for '+pair)
        data = candles(path, START, END, BAR)
        result[pair] = dict(sha256=digest, first=compare(data,pair,START,SPLIT),
                            second=compare(data,pair,SPLIT,END))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path('data/build17'))
    print(json.dumps(run(parser.parse_args().data), indent=2, allow_nan=False))
