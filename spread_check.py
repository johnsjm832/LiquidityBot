"""Supplemental QQQ cost sensitivity for the frozen Build 11 long-only rule."""
import argparse
import json
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
from statistics import median

from calibration import NS, nanos, spread
from core_data import SPLITS
from engine import Policy, execute_day
from experiment import match, outcome, unit
from lab import digest, panel
from strategies import contextual, unconditional


def estimate(t, record):
    if t["symbol"] != "QQQ" or t["side"] != 1:
        raise ValueError("wrong instrument or direction")
    entry = spread(record["entry"], t["entry_time"]*NS)
    if t["reason"] == "timeout":
        when = (t["exit_bar"]+60)*NS
    else:
        hit = record.get("hit")
        if not hit or hit["x"] != "V":
            raise ValueError("missing trigger")
        when = nanos(hit["t"])
        price = D(str(hit["p"]))
        if not t["exit_bar"]*NS <= when < (t["exit_bar"]+60)*NS:
            raise ValueError("wrong minute")
        if t["reason"] in ("stop", "gap_stop", "both_stop"):
            if price > t["stop"]:
                raise ValueError("inconsistent stop")
        elif t["reason"] != "target" or price < t["target"]:
            raise ValueError("inconsistent target")
    exit_spread = spread(record["exit"], when)
    cost = (entry[0]+exit_spread[0])*t["units"]
    extra = (t["entry"]+t["price"])*t["units"]/20000
    return dict(old=outcome(t), net=(t["gross"]-cost)/unit(t),
                stressed=(t["gross"]-cost-extra)/unit(t),
                widths=[entry[1],exit_spread[1]], max_age=max(entry[2],exit_spread[2]))


def summary(rows):
    return dict(n=len(rows), median_full_bps=median(v for x in rows for v in x["widths"]) if rows else None,
                max_age_ns=max((x["max_age"] for x in rows), default=None),
                **{key:sum(x[key] for x in rows) for key in ("old","net","stressed")})


def check(root):
    raw = (root/"quotes/build11.json").read_bytes()
    quotes = json.loads(raw)
    periods, combined, excluded = {}, [], Counter()
    cuts = (100, 10, 5, 2)
    diagnostics = {str(k):{} for k in cuts}
    for split in SPLITS:
        rows = []
        for day, group in panel(root, split):
            if "QQQ" not in group:
                continue
            def trades(decide):
                return execute_day(day, {"QQQ":group["QQQ"]}, decide, Policy(), D(10000))[0]
            for t in trades(contextual):
                match([t], trades(unconditional))
                try:
                    rows.append(estimate(t, quotes[str(t["entry_time"])]))
                except (ValueError, KeyError) as err:
                    excluded[str(err)] += 1
        periods[split] = summary(rows)
        combined.extend(rows)
        for cut in cuts:
            diagnostics[str(cut)][split] = summary([x for x in rows if x["widths"][0] <= cut])
    for cut in cuts:
        diagnostics[str(cut)]["all"] = summary([x for x in combined if x["widths"][0] <= cut])
    return dict(periods=periods, matched=summary(combined), excluded=excluded,
                exploratory_max_entry_spread_bps=diagnostics, source_digest=digest(raw))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data"))
    print(json.dumps(check(parser.parse_args().root), default=str, sort_keys=True, indent=2))
