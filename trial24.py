"""Same-entry counterfactual exits. No access to portfolio budgets or sizing."""
import json
from contextlib import closing

import live_bars

HORIZONS = (3600, 7200, 14400)
NAMES = ('1h', '2h', '4h', 'trail', 'volatility', 'structure')


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS exit_trials(
        book TEXT, bar INTEGER, pair TEXT, done INTEGER, payload TEXT,
        PRIMARY KEY(book,bar,pair)) WITHOUT ROWID""")
    db.execute('CREATE INDEX IF NOT EXISTS unfinished ON exit_trials(done) WHERE done=0')


def persist(db, trial):
    done = all('out' in a for a in trial['arms'].values())
    db.execute('''INSERT INTO exit_trials VALUES(?,?,?,?,?) ON CONFLICT(book,bar,pair)
               DO UPDATE SET done=excluded.done,payload=excluded.payload''',
               (trial['book'],trial['bar'],trial['pair'],int(done),json.dumps(trial, allow_nan=False)))


def start(db, row, book):
    """Freeze one entry and the pre-entry support and range estimates."""
    trial = {k:row[k] for k in ('bar','pair','at','last','exchange','entry','entry_bid',
                                'rate','units','distance','gap')}
    base = dict(stop=row['stop'], hold=row['hold'], target=row['target'])
    arms = {f'{h//3600}h':dict(hold=h,stop=row['stop']) for h in HORIZONS}
    arms['trail'] = base.copy()
    floor = row['entry'] * (1 + row['rate']) / (1 - row['rate'])
    arms['volatility'] = dict(base, target=max(floor, row['entry']+1.5*row['range15']))
    support = row['support']
    arms['structure'] = dict(base, stop=max(row['stop'],support) if support < row['entry_bid'] else row['stop'])
    trial.update(book=book, sequence=row.get('sequence'), arms=arms, high=row['entry'], low=row['entry_bid'])
    persist(db, trial)


def advance(trial, quotes, ttl):
    """Consume each observed bid once. Stops precede targets and timeouts."""
    updated = False
    for quote in quotes:
        stamp, exchange, bid, ask = quote[:4]
        sequence = quote[4] if len(quote)>4 else None
        if not live_bars.advances(trial,stamp,exchange,sequence):
            continue
        trial['sequence'] = sequence
        updated = True
        trial.update(last=stamp, exchange=exchange, high=max(trial['high'],bid),
                     low=min(trial['low'],bid), gap=trial['gap'] or stamp-trial['last']>ttl)
        entry, size = trial['entry'], trial['units']
        for name, arm in trial['arms'].items():
            if 'out' in arm:
                continue
            if name == 'trail' and bid >= entry+trial['distance']:
                arm['stop'] = max(arm['stop'], bid-trial['distance'])
            if name in ('volatility', 'structure'):
                floor = entry*(1+trial['rate'])/(1-trial['rate'])
                if bid >= max(floor,entry+trial['distance']):
                    arm['stop'] = max(arm['stop'], floor)
            if bid <= arm['stop']:
                reason = 'stop'
            elif 'target' in arm and bid >= arm['target']:
                reason = 'target'
            elif stamp >= trial['at'] + arm['hold']:
                reason = 'timeout'
            else:
                continue
            costs = (bid+entry)*size*trial['rate']
            arm.update(out=stamp, exit=bid, exit_ask=ask, exit_exchange=exchange, exit_sequence=sequence,
                       reason=reason, gap=trial['gap'], costs=costs, net=(bid-entry)*size-costs,
                       mfe=(trial['high']-entry)*size, mae=(trial['low']-entry)*size)
        if all('out' in arm for arm in trial['arms'].values()):
            break
    return updated


def follow(db, now, quote_rows, ttl):
    rows = db.execute("SELECT payload FROM exit_trials WHERE done=0").fetchall()
    # Only the research worker updates these rows. Finish reads before taking the write lock.
    changed = []
    for payload, in rows:
        trial = json.loads(payload)
        with closing(quote_rows(db,trial['pair'],trial['last'],now,trial.get('sequence'))) as quotes:
            if advance(trial, quotes, ttl):
                changed.append(trial)
    with db:
        for trial in changed:
            persist(db, trial)


def comparisons(db, book, rows, trades):
    """Pair only final, gap-free alternatives with their actual closed trade."""
    by_key = {(t['bar'],t['pair']):t for t in rows}
    stats = {name:dict(name=name,n=0,baseline=0,alternative=0,pending=0,gaps=0) for name in NAMES}
    for bar, pair, payload in db.execute(
            'SELECT bar,pair,payload FROM exit_trials WHERE book=?',(book,)):
        r = by_key.get((bar,pair))
        if not r:
            continue
        arms = json.loads(payload)['arms']
        if r in trades:
            r['alternatives'] = arms
        for name, arm in arms.items():
            s = stats[name]
            if 'out' not in arm or 'out' not in r:
                s['pending'] += 1
            elif r['gap'] or arm['gap']:
                s['gaps'] += 1
            else:
                s['n'] += 1
                s['baseline'] += r['net']
                s['alternative'] += arm['net']
    return list(stats.values())
