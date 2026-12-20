import unittest
from dataclasses import replace
from datetime import date

from core_data import Bar, start
from engine import D, Policy, Signal, execute_day

DAY = date(2026, 2, 10)
BARS = [Bar(start(DAY)+i*60, *map(D,(100,101,99,100,10,1000))) for i in range(150)]


def once(symbol, closed):
    if len(closed) == 1:
        return Signal(1,D(2),3)


class Simulation(unittest.TestCase):
    def run_sim(self, data=None, fn=once, **opts):
        policy = Policy(**opts)
        return execute_day(DAY, data or {"QQQ":BARS}, fn, policy, policy.capital)

    def test_causal_and_cost(self):
        seen = []
        def strategy(symbol, history):
            self.assertIsInstance(history,tuple)
            seen.append(history[-1].stamp)
            return once(symbol,history)
        t = self.run_sim(fn=strategy)[0][0]
        self.assertEqual(t["decision"], seen[0]+60)
        self.assertEqual(t["entry_time"], seen[0]+60)
        self.assertEqual(t["exit_bar"],seen[0]+180)
        self.assertEqual(t["units"],12)
        self.assertEqual(t["net"],D("-.24"))

    def test_conflict_stop_first(self):
        b = BARS.copy()
        b[1] = b[1]._replace(high=D(106), low=D(97))
        self.assertEqual(self.run_sim({"SPY":b})[0][0]["reason"],"both_stop")

    def test_adverse_gap(self):
        b = BARS.copy()
        b[2] = b[2]._replace(opening=D(94),low=D(93))
        t = self.run_sim({"BTC":b})[0][0]
        self.assertEqual(t["reason"],"gap_stop")
        self.assertLess(t["net"],-t["planned"])

    def test_unavailable(self):
        self.assertEqual(self.run_sim({"QQQ":BARS[:3]+BARS[4:]})[1]["incomplete_horizon"],1)
        self.assertEqual(self.run_sim(delay=1)[0][0]["entry_time"],start(DAY)+120)

    def test_account_limits(self):
        trades, rejected = self.run_sim({k:BARS for k in ("SPY","BTC","QQQ")},
                                         portfolio=D(".10"), exposure=D(".10"))
        self.assertLessEqual(sum(t["notional"] for t in trades),1000)
        self.assertEqual(sum(rejected.values()),2)

    def test_daily(self):
        trades,_ = self.run_sim(fn=lambda *_: Signal(1,D(2),1))
        self.assertLessEqual(sum(t["planned"] for t in trades),100)
        self.assertLess(len(trades),10)

    def test_short_and_validation(self):
        self.assertFalse(self.run_sim(fn=lambda *_:Signal(-1,D(1)))[0])
        for bad in (D(0),D("NaN"),D("Infinity")):
            with self.assertRaises(ValueError):
                Signal(1,bad)
        with self.assertRaises(ValueError):
            replace(Policy(),delay=-1)
