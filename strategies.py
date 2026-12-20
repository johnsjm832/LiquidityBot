"""Research callbacks. The built-in clock control tests the engine, not a trading edge."""
from decimal import Decimal

from engine import Signal


def clock(symbol, history):
    """One fixed-time long control with a 0.5% stop based on the last close."""
    if len(history) == 30:
        return Signal(1, history[-1].close * Decimal(".005"))


REGISTRY = {"clock": clock}
