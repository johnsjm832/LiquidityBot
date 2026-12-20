import unittest
from datetime import date, datetime, time
from decimal import Decimal as D
from pathlib import Path

from research import NY, compare, control, pins, size_ledger
from simulate import simulate_day
from test_simulate import signal


class Calibration(unittest.TestCase):
    def setUp(self):
        self.bars = [(0, 110, 98, 100), (60, 103, 99, 100),
                     (120, 104, 99, 100), (180, 102, 99, 101)]
        self.opens = {0:D(100), 60:D(100), 120:D(100), 180:D(101)}

    def fills(self, trials, **opts):
        return simulate_day(self.bars, self.opens, trials, 240, 1, D(5), D(2), D(1), **opts)

    def test_cost_boundary(self):
        limit = D("0.0714")
        self.assertEqual(len(self.fills([signal()], cost_limit=limit)[0]), 1)
        self.assertEqual(self.fills([signal()], cost_limit=D(".07"))[1], {"cost_limit": 1})

    def test_latency(self):
        delayed = self.fills([signal()], delay=1)[0][0]
        self.assertEqual((delayed["entry"], delayed["entry_time"]), (101, 180))
        self.assertEqual(self.fills([signal()], delay=2)[1], {"closed": 1})

    def test_used_sweep_cannot_veto(self):
        trades, skips = self.fills([signal(), signal(stamp=180), signal("short", 180, 120)])
        self.assertEqual(skips, {"repeat": 1})
        self.assertEqual(len(trades), 2)

    def test_negative_delay(self):
        with self.assertRaises(ValueError):
            self.fills([signal()], delay=-1)


class Sizing(unittest.TestCase):
    @staticmethod
    def trade(stamp, stop):
        return dict(day="2026-01-01", symbol="BTCUSDT", entry_time=stamp,
                    entry=D(100), stop=D(stop), net_r=D("-1.5"))

    def test_daily_reservations_and_reset(self):
        trades = [self.trade(i, 80) for i in range(8)]
        trades.append(dict(self.trade(9, 80), day="2026-01-02"))
        orders = size_ledger(trades)
        self.assertEqual(len(orders), 5)
        self.assertEqual(sum(x["planned_loss"] for x in orders[:4]), 100)
        self.assertLess(orders[0]["pnl"], -25)

    def test_notional_cap(self):
        order = size_ledger([self.trade(0, "99.99")])[0]
        self.assertEqual(order["units"], 25)
        self.assertLess(order["planned_loss"], 25)

    def test_control_uses_only_past_hits(self):
        day = date(2026, 1, 1)
        t = int(datetime.combine(day, time(10), NY).timestamp())
        trial = dict(self.trade(t+86400, 98), direction="long")
        prior = (day, {t:D(100)}, {t:(105, 99, 104)})
        self.assertIsNone(control(trial, [(*prior, {t-60})]))
        self.assertEqual(control(trial, [(*prior, {t+60})])["reason"], "target")


class MonthlyRegression(unittest.TestCase):
    def test_manifest(self):
        self.assertEqual(len(pins()), 9)

    def test_local_replay(self):
        root = Path("data/monthly")
        if not all((root / name).is_file() for name in pins()):
            self.skipTest("monthly sample unavailable")
        result = compare(root)
        for period, count in [("early", 82), ("later", 40)]:
            self.assertEqual(result[period]["baseline"]["metrics"]["count"], count)
            for name, scenario in result[period].items():
                for trade in scenario["trades"]:
                    if name in ("FVG", "IFVG"):
                        self.assertEqual(trade["methods"], [name])
                    if name.startswith("screened") and trade["reason"] != "gap_stop":
                        self.assertLessEqual(trade["cost_r"], D(".25"))
                    if trade["control"]:
                        self.assertLess(trade["control"]["entry_time"], trade["entry_time"])
