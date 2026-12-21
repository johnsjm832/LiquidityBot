"""Research callbacks. The built-in clock control tests the engine, not a trading edge."""
from decimal import Decimal

from engine import Signal


def clock(symbol, history):
    """One fixed-time long control with a 0.5% stop based on the last close."""
    if len(history) == 30:
        return Signal(1, history[-1].close * Decimal(".005"))


REGISTRY = {"clock": clock}


def context(symbol, history):
    """The frozen 10:00 decision and a diagnostic tag, even on non-signal days."""
    if len(history) != 30 or symbol not in ("SPY", "QQQ", "BTC"):
        return None
    first, second = history[:15], history[15:]
    high1, low1 = max(b.high for b in first), min(b.low for b in first)
    high2, low2 = max(b.high for b in second), min(b.low for b in second)
    high, low = max(high1, high2), min(low1, low2)
    width = high - low
    if not width:
        return None
    close = history[-1].close
    expansion = high2 - low2 > high1 - low1
    distance = width / 2
    hold = 30
    if symbol == "QQQ":
        vwap = sum(b.turnover for b in history) / sum(b.volume for b in history)
        rising = sum(b.volume for b in history[25:]) > sum(b.volume for b in history[20:25])
        trend = close > max(history[0].opening, vwap) and (high - close)*3 <= width
        take = trend and rising
        tag = "trend" if trend else "other"
        tag += "_rising" if rising else "_flat_or_lower"
    elif symbol == "SPY":
        take = low2 < low1 and low1 < close < high1
        tag = "compressed_first" if expansion else "other"
    else:
        take = expansion and close > high1
        tag = "expanded" if expansion else "other"
        distance = max(distance, close * Decimal(".006"))
        hold = 60
    return Signal(1, distance, hold), take, tag


def contextual(symbol, history):
    item = context(symbol, history)
    if item and item[1]:
        return item[0]


def unconditional(symbol, history):
    item = context(symbol, history)
    if item:
        return item[0]


REGISTRY.update(contextual=contextual, unconditional=unconditional)
