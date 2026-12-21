"""Generate an offline review journal for independent Build 11 simulations."""
import json
from pathlib import Path

from engine import Policy, execute_day
from lab import SPLITS, panel
from strategies import contextual


def examples(root):
    rows = []
    for split in SPLITS:
        for day, group in panel(root, split):
            for symbol, bars in group.items():
                trades, _ = execute_day(day, {symbol:bars}, contextual, Policy(), Policy().capital)
                for t in trades:
                    end = (t["exit_bar"] - bars[0].stamp)//60
                    run = bars[30:end+1]
                    risk = t["entry"] - t["stop"]
                    rows.append(dict(symbol=symbol, day=str(day), split=split,
                        candles=[[float(v) for v in (b.opening,b.high,b.low,b.close,b.volume)]
                                 for b in bars[:end+1]],
                        levels=[float(t[k]) for k in ("entry","target","stop","price")],
                        units=str(t["units"]), reason=t["reason"],
                        net=float(t["net"]/(risk*t["units"])),
                        mfe=float(max(b.high-t["entry"] for b in run)/risk),
                        mae=float(min(b.low-t["entry"] for b in run)/risk)))
    return sorted(rows,key=lambda r:(r["symbol"],r["day"]),reverse=True)


if __name__ == "__main__":
    records = examples(Path("data"))
    template = Path(__file__).with_name("review.html").read_text()
    out = Path("reports/LiquidityBot-Replay.html")
    out.parent.mkdir(exist_ok=True)
    out.write_text(template.replace("/*TRADES*/[]",json.dumps(records)))
    print(len(records),out.resolve())
