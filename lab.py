"""Repeatable offline research. No broker, credentials, network or reserved-period reads."""
import argparse
import hashlib
import json
import random
from collections import Counter, defaultdict
from dataclasses import asdict, replace
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
from statistics import mean

from core_data import EXPERIMENTAL, SPLITS, UNIVERSE, complete, inputs
from engine import Policy, execute_day
from strategies import REGISTRY

ROOT = Path(__file__).resolve().parent
CUTOFF = date(2026, 6, 1)
CODE = ("lab.py", "strategies.py", "engine.py", "simulate.py", "core_data.py",
        "sessions.py", "audit.py", "signals.py", "core_pins.json")


def encode(value):
    return json.dumps(value, sort_keys=True, default=str, allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint():
    return {name: digest((ROOT/name).read_bytes()) for name in CODE}


def panel(root, split):
    first, end = map(date.fromisoformat, SPLITS[split])
    if not first < end <= CUTOFF:
        raise ValueError("reserved dates")
    sessions = defaultdict(dict)
    for symbol, day, bars in inputs(root, split):
        if symbol not in UNIVERSE or not first <= day < end or symbol in sessions[day]:
            raise ValueError("unexpected or duplicate session")
        sessions[day][symbol] = bars
    days = [first + timedelta(days=i) for i in range((end-first).days)]
    calendar = json.loads((ROOT/"core_pins.json").read_text())[split]["iex"]
    for day in days:
        expected = set(UNIVERSE) if day.isoformat() in calendar else {"BTC"}
        if set(sessions[day]) != expected or not all(sessions[day].values()):
            raise ValueError(f"missing instrument on {day}")
    return [(day, sessions[day]) for day in days]


def uncertainty(daily, seed=137):
    """Descriptive circular block bootstrap of mean daily P&L, zero days included."""
    if len(daily) < 20:
        return None
    rng = random.Random(seed)
    values = [float(v) for v in daily]
    n = len(values)
    samples = []
    for _ in range(1000):
        sample = []
        while len(sample) < n:
            start = rng.randrange(n)
            sample.extend(values[(start+i) % n] for i in range(5))
        samples.append(mean(sample[:n]))
    samples.sort()
    return [samples[24], samples[974]]


def summarize(trades):
    pnl = [x["net"] for x in trades]
    gains = sum(v for v in pnl if v > 0)
    losses = -sum(v for v in pnl if v < 0)
    return dict(n=len(pnl), net=sum(pnl), costs=sum(x["costs"] for x in trades),
                gross=sum(x["gross"] for x in trades), wins=sum(v > 0 for v in pnl),
                profit_factor=gains/losses if losses else None,
                mean_net=mean(pnl) if pnl else None, exits=Counter(x["reason"] for x in trades))


def replay(sessions, decide, policy, full_only=False):
    equity = peak = policy.capital
    drawdown = D(0)
    ledger, curve = [], []
    skipped = Counter()
    coverage = Counter()
    for day, group in sessions:
        usable = {}
        for symbol, bars in group.items():
            ok = complete(bars, day)
            coverage[symbol + ("_complete" if ok else "_partial")] += 1
            if ok or not full_only:
                usable[symbol] = bars
        trades, rejected = execute_day(day, usable, decide, policy, equity)
        skipped.update(rejected)
        ledger.extend(trades)
        net = sum(t["net"] for t in trades)
        equity += net
        peak = max(peak, equity)
        drawdown = max(drawdown, (peak-equity)/peak)
        curve.append(dict(date=day.isoformat(), net=net, equity=equity))
    stats = summarize(ledger)
    symbols = EXPERIMENTAL if "SPCX_complete" in coverage or "SPCX_partial" in coverage else UNIVERSE
    if symbols == EXPERIMENTAL and any(key.split("_")[0] in UNIVERSE for key in coverage):
        raise ValueError("SPCX requires its own replay")
    stats.update(end_equity=equity, max_close_drawdown=drawdown,
                 mean_day_interval=uncertainty([c["net"] for c in curve]) if ledger else None,
                 symbols={s:summarize([x for x in ledger if x["symbol"] == s]) for s in symbols},
                 coverage=coverage, skipped=skipped)
    return dict(stats=stats, ledger=ledger, curve=curve)


def scenarios(policy):
    return {"base": policy, "double_cost": replace(policy, etf_bps=2*policy.etf_bps,
             btc_bps=2*policy.btc_bps), "delayed":replace(policy, delay=policy.delay+1),
            "complete_only":policy}


def run(root, name, policy=Policy()):
    decide = REGISTRY[name]
    variants = scenarios(policy)
    config = dict(strategy=name, versions=fingerprint(), splits=SPLITS,
                  scenarios={k:asdict(v) for k,v in variants.items()})
    results = {}
    for split in SPLITS:
        dataset = panel(root, split)
        results[split] = {k:replay(dataset, decide, v, k=="complete_only")
                          for k,v in variants.items()}
    return dict(config=config, results=results)


def save(folder, report):
    raw = encode(report)
    run_id = digest(raw)
    path = folder/run_id
    summary = {s:{k:v["stats"] for k,v in r.items()} for s,r in report["results"].items()}
    files = {"run.json":raw, "summary.json":encode(summary)}
    path.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        target = path/name
        try:
            with target.open("xb") as stream:
                stream.write(data)
        except FileExistsError:
            if target.read_bytes() != data:
                raise ValueError(f"result changed on disk: {target}")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("strategy", choices=sorted(REGISTRY))
    parser.add_argument("--root", type=Path, default=Path("data"))
    parser.add_argument("--output", type=Path, default=Path("reports/lab"))
    args = parser.parse_args()
    print(save(args.output, run(args.root, args.strategy)))
