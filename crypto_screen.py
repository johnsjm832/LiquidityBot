"""Build 17. Offline Coinbase spot event study. See BUILD17.md."""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from statistics import correlation, fmean, median, pstdev
from typing import NamedTuple

PRODUCTS = ('BTC-USD','ETH-USD','ZEC-USD','SOL-USD')  # Frozen Build 17

BAR, DAY = 900, 86400
START = int(datetime(2026, 11, 24, tzinfo=timezone.utc).timestamp())
SPLIT, END = START + 20 * DAY, START + 30 * DAY
AUDIT = END + DAY + 6 * 3600 + 45 * 60
RULES = ('momentum', 'retest', 'reversion', 'sweep')


class Candle(NamedTuple):
    o: float
    h: float
    l: float
    c: float
    v: float


def candles(path, start, end, step):
    data = {}
    with path.open() as f:
        for raw, *fields in csv.reader(f):
            t = int(raw)
            b = Candle(*map(float, fields))
            if (t in data or not start <= t < end or t % step or
                    not all(map(isfinite, b)) or b.v <= 0 or
                    not 0 < b.l <= min(b.o, b.c) <= max(b.o, b.c) <= b.h):
                raise ValueError(f'invalid or duplicate bar {path} {t}')
            data[t] = b
    return data


def signals(bars):
    if len(bars) != 6:
        raise ValueError('need six closed bars')
    prior, last = bars[:-1], bars[-1]
    low = min(b.l for b in prior)
    level = max(b.h for b in prior[:-1])
    closes = [b.c for b in prior]
    sd = pstdev(closes)
    return dict(
        sweep=last.l < low < last.c,
        retest=prior[-1].c > level and last.l <= level < last.c,
        momentum=last.c > max(b.h for b in prior) and last.v > fmean(b.v for b in prior),
        reversion=sd > 0 and last.c < last.o and last.c <= fmean(closes) - 1.5 * sd,
    )


def bp(entry, exit_price):
    return 10000 * (exit_price / entry - 1)


def profile(series, common, start, end):
    times = sorted(common)
    if len(times) < 2:
        raise ValueError('insufficient common history')
    returns = {p: [bp(data[t].o, data[t].c) for t in times] for p, data in series.items()}
    btc = returns['BTC-USD']
    result = {}
    for p, r in returns.items():
        blocks = defaultdict(list)
        for t, move in zip(times, r):
            blocks[t % DAY // 21600 * 6].append(abs(move))
        result[p] = dict(
            missing=sum(t not in series[p] for t in range(start, end, BAR)),
            sd_bp=pstdev(r),
            btc_corr=correlation(r, btc) if pstdev(r) and pstdev(btc) else None,
            mean_abs_bp_by_utc_start={str(k): fmean(v) for k, v in blocks.items()})
    return result


def opportunities(common, start, end, hold=4):
    # Entry index zero. Last signal bar -1. Delayed exit at hold + 1.
    return [t for t in range(start + 6 * BAR, end - (hold + 1) * BAR, BAR)
            if all(t + i * BAR in common for i in range(-6, hold + 2))]


def events(data, times, hold=4, spacing=4, rules=RULES):
    clocks = defaultdict(list)
    outcome = {}
    for t in times:
        outcome[t] = bp(data[t].o, data[t + hold * BAR].o)
        clocks[t % DAY].append(outcome[t])
    samples = {r: [] for r in rules}
    for t in times:
        active = signals([data[t - i * BAR] for i in range(6, 0, -1)])
        peers = clocks[t % DAY]
        if len(peers) < 2:
            continue
        control = (sum(peers) - outcome[t]) / (len(peers) - 1)
        delayed = bp(data[t + BAR].o, data[t + (hold + 1) * BAR].o)
        for r, sample in samples.items():
            if active[r] and (not sample or t - sample[-1][0] >= spacing * BAR):
                sample.append((t, outcome[t], control, delayed))
    return samples


def summary(sample):
    if not sample:
        return dict(n=0, days=0)
    times, gross, controls, delayed = zip(*sample)
    avg = fmean(gross)
    return dict(n=len(times), days=len({t // DAY for t in times}),
                gross=avg, control=fmean(controls), excess=avg - fmean(controls),
                median=median(gross), net20=avg - 20, net40=avg - 40, net120=avg - 120,
                delayed20=fmean(delayed) - 20,
                ex_best20=(sum(gross) - max(gross)) / (len(times) - 1) - 20
                if len(times) > 1 else None)


def select(screen):
    eligible = [r for r, s in screen.items() if s['n'] >= 30 and s['days'] >= 10]
    return min(eligible, key=lambda r: (-screen[r]['excess'], r), default=None)


def passes(s):
    return (s['n'] >= 20 and s['days'] >= 7 and
            all(s[k] > 0 for k in ('excess', 'net40', 'delayed20', 'ex_best20')))


def phase(series, start, end, picks=None):
    common = set(range(start, end, BAR)).intersection(*series.values())
    times = opportunities(common, start, end)
    out = dict(common=len(common), eligible=len(times),
               markets=profile(series, common, start, end), screen={})
    for p, data in series.items():
        samples = events(data, times)
        names = RULES if picks is None else [picks[p]]
        out['screen'][p] = {r: summary(samples[r]) for r in names if r is not None}
    return out


def quote_audit(root):
    end = AUDIT + 4 * 3600
    minutes = {p: candles(root / f'minute-{p}.csv', AUDIT, end, 60) for p in PRODUCTS}
    spreads = defaultdict(list)
    with (root / 'spreads.csv').open() as f:
        for stamp, p, raw in csv.reader(f):
            t, spread = int(float(stamp) // 60) * 60, float(raw)
            if not isfinite(spread) or spread < 0 or p not in minutes:
                raise ValueError('bad spread')
            if t in minutes[p]:
                spreads[p].append(10000 * spread / minutes[p][t].o)
    return {p: dict(minutes=len(minutes[p]), samples=len(spreads[p]),
                    median_bp=median(spreads[p]) if spreads[p] else None) for p in PRODUCTS}


def paired_sol(path, start):
    end = start + 30 * DAY
    data = candles(path, start, end, BAR)
    times = opportunities(data, start, end, hold=16)
    samples = [events(data, times, hold=h, spacing=16, rules=('momentum',))['momentum']
               for h in (4, 16)]
    if [x[0] for x in samples[0]] != [x[0] for x in samples[1]]:
        raise ValueError('unmatched entries')
    short, long = map(summary, samples)
    qualifies = (long['n'] >= 30 and long['days'] >= 10 and passes(long)
                 and long['gross'] > short['gross'] and long['excess'] > short['excess'])
    return dict(missing=30 * DAY // BAR - len(data), eligible=len(times),
                one_hour=short, four_hours=long, qualifies=qualifies)


def run(root, check=False):
    files = [root / f'{p}.csv' for p in PRODUCTS]
    series = {p: candles(path, START, END, BAR) for p, path in zip(PRODUCTS, files)}
    discovery = phase(series, START, SPLIT)
    picks = {p: select(screen) for p, screen in discovery['screen'].items()}
    files += [root / f'minute-{p}.csv' for p in PRODUCTS] + [root / 'spreads.csv']
    result = dict(discovery=discovery, picks=picks, quote_audit=quote_audit(root),
                  sha256={f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files})
    if check:
        out = phase(series, SPLIT, END, picks)
        result['check'] = out
        result['deeper_study'] = [p for p, r in picks.items() if r
            and passes(discovery['screen'][p][r]) and passes(out['screen'][p][r])]
        result['paired_sol'] = {}
        for tag, days in [('sep', 60), ('oct', 30)]:
            path = root / f'{tag}-SOL-USD.csv'
            result['sha256'][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            result['paired_sol'][tag] = paired_sol(path, START - days * DAY)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path('data/build17'))
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    print(json.dumps(run(args.data, args.check), indent=2, allow_nan=False))
