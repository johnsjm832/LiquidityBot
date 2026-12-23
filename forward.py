"""Closed-bar shadow fills. No account access, broker orders or changes to research screens."""
from decimal import Decimal as D

from adaptive import WINDOWS, choose
from core_data import complete, start
from engine import Policy, Signal, allocate
from simulate import resolve_exit

VERSION = 'shadow-2'
POLICY = Policy()
REASONS = {'target_below_cost':'Target cannot cover costs', 'limit':'Portfolio limit',
           'below_minimum':'Below minimum size', 'invalid_levels':'Invalid levels'}


def reserve(symbol, signal, entry, minute, peers, policy=POLICY):
    """One capital pool per day and mode. A same-minute exit still reserves capital."""
    room = policy.capital * policy.portfolio
    remaining = policy.capital * policy.daily
    for peer in peers:
        if 'order' not in peer:
            continue
        order = peer['order']
        # Do not use a later exit price to size an earlier trade.
        spent = D(order['planned'])
        if 'exit' in peer and peer['exit'][0] < minute:
            spent = max(spent, -D(peer.get('pnl', '0')))
        else:
            room -= D(order['notional'])
        remaining -= spent
    return allocate(symbol, signal, entry, policy, policy.capital, room,
                    min(remaining, policy.capital*policy.risk), require_net=True)


def settle(row, bars, end, received):
    order = row['order']
    entry, stop, target, rate, qty = (D(order[k]) for k in ('entry','stop','target','rate','units'))
    for j in range(row['minute'], min(len(bars), end)):
        b = bars[j]
        t = b.stamp
        _, price, reason = resolve_exit({t:(b.high,b.low,b.close)}, {t:b.opening},
                                        t,t+60,stop,target,1)
        if reason == 'timeout' and j+1 < end:
            continue
        pnl = (price-entry)*qty - (entry+price)*qty*rate
        row.update(state=reason, exit=[j,float(price)], exit_seen=received, pnl=str(pnl),
                   net=round(float(pnl/(qty*(entry-stop))),3))
        return
    row['state'] = 'Open · data gap' if row['missing'] else 'Open'


def analyze(day, symbol, bars, expected, *, received=None, previous=None, peers=()):
    """Persist each window once. A window seen at least a minute late is replay only."""
    n = len(bars)
    if not (n and n <= expected <= 150 and complete(bars,day,required=n)):
        raise ValueError('invalid or missing minute')
    origin = start(day)
    row = dict(previous or {})
    row.update(symbol=symbol, day=str(day), version=VERSION,
               candles=[[float(x) for x in b[1:6]] for b in bars], missing=expected-n)
    row['checks'] = list(row.get('checks', []))
    row['observations'] = list(row.get('observations', []))
    if symbol == 'SPCX':
        row.update(state='Observation only', mode='Observation')
        return row
    if 'exit' in row or 'rejected' in row:
        return row
    for i in WINDOWS:
        if i > n or 'setup' in row:
            break
        if any(k==i for k,_ in row['checks']):
            continue
        decision = origin+i*60
        if received is not None and received < decision:
            raise ValueError('unclosed minute')
        mode = 'Forward' if received is not None and received < decision+60 else 'Replay'
        pick = choose(symbol,bars[:i])
        row['checks'].append([i,pick[0] if pick else 'Pass'])
        row['observations'].append(dict(decision=decision,received=received,mode=mode))
        row['mode'] = mode
        if pick:
            name, signal = pick
            row.update(setup=name, decision=decision, received=received,
                       side=signal.side, distance=str(signal.distance), reward=str(signal.reward),
                       hold=signal.hold, minute=i+1)
            if signal.side < 0:
                row.update(state='Short disabled', rejected='short_disabled')
                return row
    if 'setup' not in row:
        row['state'] = ('No setup' if n>=max(WINDOWS) else
                        'Incomplete evaluation · data gap' if row['missing'] else
                        'Opening range forming' if n<min(WINDOWS) else 'Waiting for next check')
        return row
    minute = row['minute']
    if n <= minute:
        row['state'] = 'Unresolved signal · data gap' if row['missing'] else 'Awaiting entry candle'
        return row
    if 'order' not in row:
        signal = Signal(1,D(row['distance']),row['hold'],D(row['reward']))
        same_pool = [p for p in peers if p.get('mode')==row['mode'] and
                     p.get('day')==str(day) and p.get('symbol')!=symbol]
        order, error = reserve(symbol, signal, bars[minute].opening, minute, same_pool)
        if error:
            row.update(state=REASONS[error], rejected=error)
            return row
        row.update(order={k:str(v) for k,v in order.items()}, entry_at=bars[minute].stamp,
                   entry_seen=received, levels=[float(order[k]) for k in ('entry','stop','target')])
    settle(row,bars,minute+row['hold'],received)
    return row
