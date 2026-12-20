"""Offline IEX spread sensitivity and independent missing-minute audit."""
import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path
from statistics import median

from core import compare, evaluate, selected, setups
from core_data import SPLITS, UNIVERSE, complete, inputs, start

NS = 10**9


def nanos(text):
    match = re.fullmatch(r"(.*?)(?:\.(\d{1,9}))?Z", text)
    if not match:
        raise ValueError("UTC timestamp required")
    whole, fraction = match.groups()
    return int(datetime.strptime(whole, "%Y-%m-%dT%H:%M:%S").replace(
        tzinfo=timezone.utc).timestamp()) * NS + int((fraction or "").ljust(9, "0"))


def spread(q, when):
    if not q or q.get("ax") != "V" or q.get("bx") != "V" or q["c"] != ["R"]:
        raise ValueError("missing or non-regular IEX quote")
    age = when - nanos(q["t"])
    bid, ask = D(str(q["bp"])), D(str(q["ap"]))
    if not (0 <= age <= NS and 0 < bid < ask and min(q["as"], q["bs"]) > 0):
        raise ValueError("unusable quote")
    return (ask-bid)/2, (ask-bid)*20000/(ask+bid), age


def quote_cost(t, quotes, triggers):
    if t["pair"] not in ("SPY", "QQQ"):
        raise ValueError("only same-venue equity observations are eligible")
    key = t["pair"] + "-" + str(t["stamp"])
    entry = spread(quotes.get(key), t["stamp"]*NS)
    if t["reason"] == "timeout":
        end = t["exit_bar"]+60
        exit_quote = spread(quotes.get(t["pair"]+"-"+str(end)), end*NS)
    else:
        record = triggers[key]
        hit = record["hit"]
        when = nanos(hit["t"])
        if not (t["exit_bar"]*NS <= when < (t["exit_bar"]+60)*NS and hit["x"] == "V"):
            raise ValueError("wrong trade interval or exchange")
        price = D(str(hit["p"]))
        stop = t["sign"]*(price-t["stop"]) <= 0
        target = t["sign"]*(price-t["target"]) >= 0
        if not (stop if t["reason"] == "stop" else target if t["reason"] == "target" else False):
            raise ValueError("print inconsistent with modeled exit")
        exit_quote = spread(record["quote"], when)
    net = t["gross"] - (entry[0]+exit_quote[0])/t["risk"]
    extra = (t["entry"]+t["exit_price"])/20000/t["risk"]
    return dict(old=t["net"], net=net, stressed=net-extra,
                widths=[entry[1], exit_quote[1]], age=max(entry[2], exit_quote[2]))


def sensitivity(root, ledger):
    quotes = json.loads((root/"quotes/validation.json").read_text())
    triggers = json.loads((root/"quotes/triggers.json").read_text())
    result = {}
    for pair in ("QQQ", "SPY"):
        rows = []
        excluded = Counter()
        for t in ledger:
            if t["pair"] != pair or t["delay"] or not selected(t):
                continue
            try:
                rows.append(quote_cost(t, quotes, triggers))
            except (KeyError, ValueError) as error:
                excluded[str(error)] += 1
        widths = [v for x in rows for v in x["widths"]]
        result[pair] = dict(n=len(rows), excluded=excluded,
            median_full_bps=median(widths) if widths else None,
            max_age_ns=max((x["age"] for x in rows), default=None),
            **{k:sum(x[k] for x in rows) for k in ("old", "net", "stressed")})
    return result


def prefix_trade(pair, day, bars):
    """Require every minute from open through the entire planned horizon."""
    first = start(day)
    prefix = []
    for i, b in enumerate(bars):
        if b.stamp != first + 60*i:
            break
        prefix.append(b)
    if not prefix or not complete(prefix, day, required=len(prefix)):
        return None
    for signal in setups(prefix):
        if signal["index"] + 31 > len(prefix):
            break
        if selected(dict(signal, pair=pair)):
            return evaluate(pair, prefix, signal)
    return None


def audit(root):
    report = {}
    for split in SPLITS:
        baseline = compare(root, split)
        stats = {p:Counter() for p in UNIVERSE}
        extra = []
        for pair, day, bars in inputs(root, split):
            s = stats[pair]
            s["days"] += 1
            s["missing"] += len(set(range(start(day),start(day)+9000,60))-{b.stamp for b in bars})
            if complete(bars, day):
                s["complete"] += 1
            elif pair in ("SPY","QQQ"):
                t = prefix_trade(pair, day, bars)
                if t:
                    extra.append(dict(t, pair=pair, delay=0))
                    s["additional"] += 1
                    s["additional_net"] += t["net"]
        report[split] = dict(coverage=stats, candidates=baseline["candidates"])
        if split == "validation":
            report[split]["quote_comparison"] = sensitivity(root, baseline["ledger"])
            report[split]["additional_quotes"] = sensitivity(root, extra)
    report["input_sha256"] = {name:hashlib.sha256((root/"quotes"/name).read_bytes()).hexdigest()
                              for name in ("validation.json", "triggers.json")}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data"))
    print(json.dumps(audit(parser.parse_args().root), sort_keys=True, indent=2, default=str))
