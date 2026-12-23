"""Offline event loop. A strategy sees one immutable prefix of closed bars at a time."""
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal as D, ROUND_DOWN

from core_data import EXPERIMENTAL, UNIVERSE, complete, start
from simulate import resolve_exit

ZERO = D(0)


@dataclass(frozen=True)
class Signal:
    side: int
    distance: D
    hold: int = 30
    reward: D = D(2)

    def __post_init__(self):
        if (type(self.side) is not int or self.side not in (-1, 1)
                or type(self.hold) is not int or not 1 <= self.hold < 150
                or not all(isinstance(x, D) and x.is_finite() and x > 0
                           for x in (self.distance, self.reward))):
            raise ValueError("invalid signal")


@dataclass(frozen=True)
class Policy:
    capital: D = D(10000)
    risk: D = D(".0025")
    daily: D = D(".01")
    exposure: D = D(".25")
    portfolio: D = D(".50")
    etf_bps: D = D(1)
    btc_bps: D = D(7)
    delay: int = 0
    allow_short: bool = False

    def __post_init__(self):
        values = (self.capital, self.risk, self.daily, self.exposure, self.portfolio,
                  self.etf_bps, self.btc_bps)
        if (not all(isinstance(x, D) and x.is_finite() for x in values)
                or self.capital <= 0 or not 0 < self.risk <= self.daily <= 1
                or not 0 < self.exposure <= self.portfolio <= 1
                or not 0 <= min(self.btc_bps, self.etf_bps)
                or max(self.btc_bps, self.etf_bps) >= 10000
                or type(self.delay) is not int or not 0 <= self.delay < 150
                or type(self.allow_short) is not bool):
            raise ValueError("invalid research limits")


def allocate(symbol, signal, entry, policy, equity, room, risk_room, *, require_net=False):
    """One sizing formula. Historical controls retain their original eligibility."""
    stop = entry - signal.side * signal.distance
    target = entry + signal.side * signal.reward * signal.distance
    if min(entry, stop, target) <= 0:
        return None, "invalid_levels"
    rate = (policy.btc_bps if symbol == "BTC" else policy.etf_bps) / 10000
    if require_net and (target-entry)*signal.side <= (entry+target)*rate:
        return None, "target_below_cost"
    if risk_room <= 0 or room <= 0:
        return None, "limit"
    per_unit = signal.distance + (entry + stop) * rate
    size = min(risk_room / per_unit, equity * policy.exposure / entry, room / entry)
    qty = size.quantize(D("0.00000001") if symbol == "BTC" else D(1), rounding=ROUND_DOWN)
    if qty <= 0:
        return None, "below_minimum"
    return dict(stop=stop, target=target, entry=entry, units=qty, rate=rate,
                notional=qty*entry, planned=qty*per_unit), None


def execute_day(day, sessions, decide, policy, equity):
    """Chronological entries and closed-bar accounting. No positions cross noon."""
    if set(sessions) - set(UNIVERSE) and set(sessions) != set(EXPERIMENTAL):
        raise ValueError("unknown symbol")
    begin = start(day)
    rejected = Counter()
    pending, active, ledger, usable = {}, {}, [], {}
    budget = max(ZERO, equity) * policy.daily
    loss = ZERO
    for symbol, bars in sessions.items():
        length = 0
        for i, b in enumerate(bars):
            if b.stamp != begin + 60*i:
                break
            length += 1
        prefix = tuple(bars[:length])
        if prefix and not complete(prefix, day, required=length):
            raise ValueError("invalid OHLCV")
        usable[symbol] = prefix
    for i in range(150):
        t = begin + i*60
        # Dispatch every symbol before any current-bar high, low or close is used.
        for symbol in sorted(usable):
            bars = usable[symbol]
            if symbol in active or symbol in pending or not 0 < i <= len(bars):
                continue
            signal = decide(symbol, bars[:i])
            if signal is None:
                continue
            if not isinstance(signal, Signal):
                raise ValueError("strategy must return Signal or None")
            if signal.side < 0 and not policy.allow_short:
                rejected["short_disabled"] += 1
                continue
            due = i + policy.delay
            if due + signal.hold > 150:
                rejected["outside_window"] += 1
                continue
            pending[symbol] = (due, signal, t)

        for symbol in sorted(tuple(pending)):
            due, signal, decision = pending[symbol]
            if i < due:
                continue
            del pending[symbol]
            bars = usable[symbol]
            if i + signal.hold > len(bars):
                rejected["incomplete_horizon"] += 1
                continue
            entry = bars[i].opening
            room = equity * policy.portfolio - sum(x["notional"] for x in active.values())
            risk_room = min(equity * policy.risk, budget, equity * policy.daily - loss)
            order, error = allocate(symbol, signal, entry, policy, equity, room, risk_room)
            if error:
                rejected[error] += 1
                continue
            budget -= order["planned"]
            active[symbol] = dict(**order, symbol=symbol, decision=decision, entry_time=t,
                                  side=signal.side, last=i+signal.hold-1)

        for symbol in sorted(tuple(active)):
            order = active[symbol]
            b = usable[symbol][i]
            _, price, reason = resolve_exit({t:(b.high, b.low, b.close)}, {t:b.opening},
                t, t+60, order["stop"], order["target"], order["side"])
            if reason == "timeout" and i < order["last"]:
                continue
            del active[symbol]
            gross = (price-order["entry"])*order["side"]*order["units"]
            costs = (order["entry"]+price)*order["units"]*order["rate"]
            net = gross - costs
            loss += max(ZERO, -net)
            # A gap loss beyond the planned amount also consumes remaining budget.
            budget -= max(ZERO, -net-order["planned"])
            ledger.append(dict(**order, exit_bar=t, price=price, reason=reason,
                               gross=gross, costs=costs, net=net))
    if active or pending:
        raise RuntimeError("unresolved position or signal")
    return ledger, rejected
