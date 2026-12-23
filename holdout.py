"""One-time QQQ test. Subsequent runs reproduce the consumed sample."""
import csv
import hashlib
import json
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from core_data import Bar, complete
from engine import Policy
from experiment import inspect_symbol


def sessions(root):
    pins = json.loads(Path(__file__).with_name('holdout_pins.json').read_text())
    if len(pins) != 64:
        raise ValueError('calendar mismatch')
    for key, digest in sorted(pins.items()):
        day = date.fromisoformat(key)
        raw = (root / (key+'.csv')).read_bytes()
        if not '2026-06-01' <= key <= '2026-08-31' or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(key)
        bars = []
        for symbol, ts, o,h,l,c,v,vw in csv.reader(raw.decode('ascii').splitlines()):
            if symbol != 'QQQ':
                raise ValueError(symbol)
            bars.append(Bar(int(ts), D(o), D(h), D(l), D(c), D(v), D(v)*D(vw)))
        yield day, {'QQQ':bars}


def screen(s, control):
    base = s['base']
    failed = [k for k in ('base','double_cost','delayed','complete_only') if s[k]['net_r'] <= 0]
    if base['n'] < 15:
        failed.append('sample')
    if (base['without_best'] or 0) <= 0:
        failed.append('best_trade')
    if not base['n'] or not control['n'] or base['mean_r'] <= control['mean_r']:
        failed.append('benchmark')
    return failed


def evaluate(data):
    result = inspect_symbol('QQQ', {'jun_aug':data}, Policy())
    result['complete_sessions'] = sum(complete(g['QQQ'], d) for d,g in data)
    result['failed'] = screen(result['scenarios'], result['benchmark'])
    result['decision'] = 'observe only' if result['failed'] else 'manual review'
    return result


if __name__ == '__main__':
    print(json.dumps(evaluate(list(sessions(Path('data/holdout')))), default=str, indent=2))
