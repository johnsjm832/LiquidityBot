import unittest
from decimal import Decimal as D

from core_data import Bar
from experiment import interval, test_conditions as screen
from strategies import context, contextual, unconditional


def session():
    return [Bar(i*60,D(100),D(101),D(99),D(100),D(10),D(1000)) for i in range(30)]


class ContextRules(unittest.TestCase):
    def test_one_clock_only(self):
        for n in (0,1,29,31,120):
            self.assertIsNone(contextual("SPY", (session()*4)[:n]))
            self.assertIsNone(unconditional("BTC", (session()*4)[:n]))

    def test_qqq_volume_and_vwap(self):
        b = session()
        b[-1] = b[-1]._replace(close=D(101))
        self.assertIsNone(contextual("QQQ", b))
        b[-1] = b[-1]._replace(volume=D(11),turnover=D(1100))
        self.assertEqual(contextual("QQQ", b),unconditional("QQQ", b))
        self.assertIsNotNone(contextual("QQQ", b))
        with_high_vwap = [x._replace(turnover=x.volume*D(101)) for x in b]
        self.assertIsNone(contextual("QQQ",with_high_vwap))

    def test_spy_reclaim_requires_breach(self):
        b = session()
        self.assertIsNone(contextual("SPY", b))
        b[15] = b[15]._replace(low=D(98))
        self.assertEqual(contextual("SPY", b).distance,D("1.5"))
        b[-1] = b[-1]._replace(close=D(99))
        self.assertIsNone(contextual("SPY", b))

    def test_btc_expansion_and_floor(self):
        b = [x._replace(high=D("100.1"), low=D("99.9")) for x in session()]
        b[-1] = b[-1]._replace(high=D("100.2"),close=D("100.2"))
        t = contextual("BTC",b)
        self.assertEqual(t.hold,60)
        self.assertEqual(t.distance,D("0.6012"))
        self.assertEqual(t,unconditional("BTC",b))

    def test_control_and_inference(self):
        self.assertIsNone(context("OTHER",session()))
        self.assertIsNone(interval([[(None,0)]*10]))
        self.assertEqual(interval([[(2,1)]*10]*3),[1,1])

    def test_all_screening_conditions(self):
        row=dict(n=30,net_r=1,mean_r=1,without_best=1)
        summary=dict.fromkeys(["base","double_cost","delayed","complete_only"],row)
        periods=dict.fromkeys("abc",row)
        self.assertEqual(screen(periods,summary,dict(n=90,mean_r=0)),[])
        row.update(n=0,net_r=0,mean_r=None,without_best=None)
        self.assertEqual(len(screen(periods,summary,dict(n=0))),8)


class SensitivityTests(unittest.TestCase):
    def test_side_and_as_of(self):
        from spread_check import estimate
        quote = dict(t="1970-01-01T00:01:00Z", bp=100, ap=100.02,
                     ax="V", bx="V", bs=1, c=["R"], **{"as":1})
        trade = dict(symbol="QQQ", side=1, entry_time=60, entry=D(100),
                     stop=D(99), target=D(102), units=D(1), price=D(101),
                     gross=D(1), net=D(".98"), reason="timeout", exit_bar=60)
        quotes = dict(entry=quote, exit=dict(quote,t="1970-01-01T00:02:00Z"))
        self.assertEqual(estimate(trade,quotes)["net"],D(".98"))
        with self.assertRaises(ValueError):
            estimate(trade,dict(quotes,entry=quotes["exit"]))
        with self.assertRaises(ValueError):
            estimate(dict(trade,symbol="BTC"),quotes)
        with self.assertRaises(ValueError):
            estimate(dict(trade,reason="stop"),quotes)

    def test_matching_fails_on_repriced_exit(self):
        from experiment import match
        t = dict(entry_time=120,units=1,entry=100,exit_bar=240,price=102,stop=99,
                 target=102,reason="target",net=D("1.9"))
        match([t],[dict(t,units=2,net=D("3.8"))])
        with self.assertRaises(ValueError):
            match([t],[dict(t,price=103)])
