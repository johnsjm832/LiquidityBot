"""Pure event study on complete, audited minute bars. All times are UTC seconds."""
from itertools import groupby


def trace(bars, direction, method, deadline):
    """Track just the first qualifying gap per hypothesis. Yield at bar close."""
    gap = None
    awaiting_break = method == "IFVG"
    for i, (stamp, high, low, close) in enumerate(bars):
        now = stamp + 60
        if now > deadline:
            break
        if gap is None and i >= 2:
            _, old_high, old_low, _ = bars[i-2]
            bullish = (direction == "long") == (method == "FVG")
            lower, upper = (old_high, low) if bullish else (high, old_low)
            if lower < upper:
                gap = lower, upper
                yield dict(time=now, state="formed", lower=lower, upper=upper)
        elif gap is not None:
            lower, upper = gap
            long = direction == "long"
            if awaiting_break:
                # An opposing gap must first fail on a strict closing break.
                broken = close > upper if long else close < lower
                if broken:
                    yield dict(time=now, state="inverted")
                    awaiting_break = False
            else:
                breached = low < lower if long else high > upper
                touched = low <= upper if long else high >= lower
                reclaimed = close > upper if long else close < lower
                if breached or touched:
                    state = "invalidated" if breached else (
                        "confirmed" if reclaimed else "mitigated")
                    yield dict(time=now, state=state)
                    return
        if now == deadline:
            yield dict(time=now, state="expired")
            return


def study(bars, sweeps, stop, ttl):
    """Group simultaneous levels and reject conflicting sweep directions."""
    if ttl < 1:
        raise ValueError("positive lifetime required")
    results = []
    for time, group in groupby(sweeps, key=lambda s: s["confirmed_at_utc_seconds"]):
        batch = list(group)
        sides = {s["side"] for s in batch}
        setup = dict(sweep=time, sessions=sorted({s["session"] for s in batch}))
        if len(sides) != 1 or any(s.get("conflict") for s in batch):
            results.append(dict(**setup, state="ambiguous"))
            continue
        direction = "long" if sides == {"low"} else "short"
        deadline = min(stop, time + ttl * 60)
        future = [bar for bar in bars if time <= bar[0] < deadline]
        for method in ("FVG", "IFVG"):
            log = list(trace(future, direction, method, deadline))
            if log:
                state = log[-1]["state"]
            else:
                state = "expired" if deadline <= time else "pending"
            results.append(dict(**setup, direction=direction, method=method,
                                deadline=deadline, state=state, history=log))
    return results
