"""Build 11. Compare predeclared signals with equal-clock opportunities."""
import argparse
import json
import random
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
from statistics import mean

from core_data import SPLITS, UNIVERSE, start
from engine import Policy
from lab import ROOT, digest, fingerprint, panel, replay, save, scenarios
from strategies import context, contextual, unconditional

NAMES = tuple(scenarios(Policy()))


def unit(trade):
    return trade["units"] * abs(trade["entry"] - trade["stop"])


def outcome(trade):
    return trade["net"] / unit(trade)


def stats(rows):
    pnl = [outcome(x) for x in rows]
    return dict(n=len(rows), wins=sum(x > 0 for x in pnl), gross_r=sum(t["gross"]/unit(t) for t in rows),
                cost_r=sum(t["costs"]/unit(t) for t in rows), net_r=sum(pnl),
                mean_r=mean(pnl) if rows else None, without_best=sum(pnl)-max(pnl) if rows else None,
                exits=Counter(t["reason"] for t in rows))


def test_conditions(by_period, summary, benchmark):
    base = summary["base"]
    failures = []
    if base["n"] < 30 or any(x["n"] < 5 for x in by_period.values()):
        failures.append("sample")
    if base["net_r"] <= 0:
        failures.append("base")
    if sum(x["net_r"] > 0 for x in by_period.values()) < 2:
        failures.append("consistency")
    for label in NAMES[1:]:
        if summary[label]["net_r"] <= 0:
            failures.append(label)
    if not base["without_best"] or base["without_best"] < 0:
        failures.append("best_trade")
    if not base["n"] or not benchmark["n"] or base["mean_r"] <= benchmark["mean_r"]:
        failures.append("benchmark")
    return failures


def interval(periods):
    """Resample paired selected and control observations by date within each split."""
    rng = random.Random(1101)
    samples = []
    for _ in range(2000):
        selected, control = [], []
        for days in periods:
            for offset in range(0, len(days), 5):
                first = rng.randrange(len(days))
                for j in range(min(5, len(days)-offset)):
                    a, b = days[(first+j) % len(days)]
                    if a is not None:
                        selected.append(a)
                    if b is not None:
                        control.append(b)
        if selected and control:
            samples.append(sum(selected)/len(selected)-sum(control)/len(control))
    if len(samples) < 1900:
        return None
    samples.sort()
    return [samples[int(q*(len(samples)-1))] for q in (.025, .975)]


def match(selected, control):
    ref = {t["entry_time"]:t for t in control}
    if len(ref) != len(control):
        raise ValueError("duplicate control")
    for t in selected:
        other = ref[t["entry_time"]]
        if any(t[k] != other[k] for k in ("entry", "stop", "target", "price", "reason", "exit_bar")):
            raise ValueError("different reference path")
        if abs(outcome(t) - outcome(other)) > D("1e-18"):
            raise ValueError("unmatched unit return")


def inspect_symbol(symbol, datasets, policy):
    variants = scenarios(policy)
    pools = {k:[] for k in variants}
    control, periods, tags, daily, omissions = [], {}, {}, [], Counter()
    for split, data in datasets.items():
        sessions = [(day, {symbol:g[symbol]} if symbol in g else {}) for day,g in data]
        for label, limits in variants.items():
            result = replay(sessions, contextual, limits, label == "complete_only")
            rows = result["ledger"]
            pools[label].extend(rows)
            if label != "base":
                continue
            reference = replay(sessions, unconditional, limits)["ledger"]
            match(rows, reference)
            control.extend(reference)
            periods[split] = stats(rows)
            omissions.update(result["stats"]["skipped"])
            chosen = {x["decision"]:float(outcome(x)) for x in rows}
            available = {x["decision"]:x for x in reference}
            pairs = []
            for day, group in sessions:
                key = start(day) + 1800
                t = available.get(key)
                pairs.append((chosen.get(key), float(outcome(t)) if t else None))
                if t:
                    _, take, tag = context(symbol, group[symbol][:30])
                    if take != (key in chosen):
                        raise ValueError("eligibility mismatch")
                    tags.setdefault(("taken/" if take else "passed/")+tag, []).append(t)
            daily.append(pairs)
    summary = {k:stats(v) for k,v in pools.items()}
    benchmark = stats(control)
    failures = test_conditions(periods, summary, benchmark)
    return dict(scenarios=summary, splits=periods, benchmark=benchmark, skipped=omissions,
                context={k:stats(v) for k,v in tags.items()}, advantage_interval=interval(daily),
                failed=failures, decision="retain for review" if not failures else "do not advance")


def experiment(root, output):
    policy = Policy()
    dataset = {s:panel(root,s) for s in SPLITS}
    detail = {s:inspect_symbol(s,dataset,policy) for s in UNIVERSE}
    versions = fingerprint()
    for name in ("experiment.py","BUILD11.md"):
        versions[name] = digest((ROOT/name).read_bytes())
    results = {s:{k:replay(days,contextual,p,k=="complete_only") for k,p in scenarios(policy).items()}
               for s, days in dataset.items()}
    config = dict(versions=versions, strategy="contextual", policy=vars(policy), splits=SPLITS)
    run = save(output, dict(config=config, results=results, independent=detail))
    joint = {s:{k:dict(net=v["stats"]["net"],n=v["stats"]["n"],skipped=v["stats"]["skipped"])
                for k,v in block.items()} for s,block in results.items()}
    return dict(run=run.name, independent=detail, joint=joint)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data"))
    parser.add_argument("--output", type=Path, default=Path("reports/lab"))
    args = parser.parse_args()
    print(json.dumps(experiment(args.root, args.output), indent=2, default=str, sort_keys=True))
