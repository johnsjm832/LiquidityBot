import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from calibration import nanos, prefix_trade, quote_cost, sensitivity, spread
from core import compare
from core_data import Bar, start


class Quotes(unittest.TestCase):
    def setUp(self):
        self.q = dict(ax="V", bx="V", c=["R"], bp=100, ap=100.02,
                      t="1970-01-01T00:00:59.999999999Z", **{"as":1,"bs":2})

    def test_nanos(self):
        self.assertEqual(nanos(self.q["t"]), 59999999999)
        self.assertEqual(spread(self.q, 60000000000)[2], 1)

    def test_fail_closed(self):
        for q in (None, dict(self.q, ax="A"), dict(self.q, bs=0),
                  dict(self.q, bp=101), dict(self.q,c=["X"])):
            with self.assertRaises(ValueError):
                spread(q, 60000000000)
        for stamp in (59999999998, 61000000000):
            with self.assertRaises(ValueError):
                spread(self.q, stamp)

    def test_btc_segregation(self):
        with self.assertRaises(ValueError):
            quote_cost(dict(pair="BTC"), {}, {})

    def test_timeout(self):
        t = dict(pair="QQQ", stamp=60, exit_bar=120, reason="timeout", risk=D(1),
                 net=D(0), gross=D(1),entry=D(100), exit_price=D(101))
        quotes = {"QQQ-60": self.q, "QQQ-180":dict(self.q,t="1970-01-01T00:03:00Z")}
        result = quote_cost(t, quotes, {})
        self.assertEqual(result["net"],D("0.98"))
        self.assertEqual(result["stressed"],D("0.96995"))

    def test_reject_wrong_trigger(self):
        t = dict(pair="SPY", stamp=60, exit_bar=120, reason="stop", sign=1, stop=99,target=102)
        hit = dict(t="1970-01-01T00:02:05Z",x="V",p=100)
        with self.assertRaisesRegex(ValueError,"inconsistent"):
            quote_cost(t, {"SPY-60":self.q}, {"SPY-60":dict(hit=hit)})

    def test_local_spreads(self):
        if not Path("data/quotes/validation.json").exists():
            self.skipTest("local quotes absent")
        result = sensitivity(Path("data"),compare(Path("data"),"validation")["ledger"])
        for pair,n,net in (("SPY",41,"-0.27"),("QQQ",24,"0.75")):
            self.assertEqual(result[pair]["n"],n)
            self.assertEqual(round(result[pair]["net"],2),D(net))


class Prefix(unittest.TestCase):
    def test_requires_full_horizon(self):
        day = date(2026,3,12)
        bars = [Bar(start(day)+i*60,D(100),D(101),D(99),D(100+i%2),D(10),D(1000))
                for i in range(60)]
        bars[15] = bars[15]._replace(high=D(103),close=D(102))
        self.assertIsNotNone(prefix_trade("SPY",day,bars[:46]))
        self.assertIsNone(prefix_trade("SPY",day,bars[:45]))
        self.assertIsNone(prefix_trade("SPY",day,bars[:33]+bars[34:]))
