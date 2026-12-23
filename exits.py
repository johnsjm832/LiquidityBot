"""Paired exit diagnostics using only previously inspected mornings."""
import json
from decimal import Decimal as D
from pathlib import Path
from statistics import median

from engine import Policy, execute_day
from lab import panel, SPLITS
from strategies import contextual


def path(trade, bars, mode):
    entry, stop = trade["entry"], trade["stop"]
    risk = entry-stop
    target = entry+risk*(1 if mode=="one" else 2)
    best = worst = entry
    if mode=="half":
        bars = bars[:len(bars)//2]
    for b in bars:
        if b.opening <= stop:
            price = b.opening
        elif b.opening >= target:
            price = target
        elif b.low <= stop:
            price = stop
        elif b.high >= target:
            price = target
        else:
            best, worst = max(best,b.high), min(worst,b.low)
            if mode=="trail":
                stop = max(stop,best-risk)
            price = b.close
            continue
        # Do not infer the order of highs and lows on the exit bar.
        best, worst = max(best,b.opening,price), min(worst,b.opening,price)
        break
    return ((price-entry-trade["rate"]*(price+entry))/risk,
            (best-entry)/risk,(entry-worst)/risk)


def study(root):
    out = {}
    for split in SPLITS:
        for day,group in panel(root,split):
            for symbol,bars in group.items():
                ts,_ = execute_day(day,{symbol:bars},contextual,Policy(),D(10000))
                for t in ts:
                    window = bars[30:90 if symbol=="BTC" else 60]
                    if window[0].stamp != t["entry_time"]:
                        raise ValueError("unexpected entry")
                    runs = {k:path(t,window,k) for k in ("base","half","one","trail")}
                    net,mfe,mae = runs["base"]
                    if abs(net-t["net"]/t["units"]/(t["entry"]-t["stop"]))>D("1e-15"):
                        raise ValueError("baseline mismatch")
                    d = out.setdefault(symbol,[])
                    d.append(dict(split=split,mfe=mfe,mae=mae,
                                  **{k:v[0] for k,v in runs.items()}))
    return {s:dict(n=len(rows),median_mfe=median(x["mfe"] for x in rows),
                   median_mae=median(x["mae"] for x in rows),
                   tests={k:dict(total=sum(x[k] for x in rows),
                                 improved=sum(x[k]>x["base"] for x in rows),
                                 latest=sum(x[k] for x in rows if x["split"]=="validation"))
                          for k in ("base","half","one","trail")}) for s,rows in out.items()}


if __name__=="__main__":
    print(json.dumps(study(Path("data")),default=str,indent=2,sort_keys=True))
