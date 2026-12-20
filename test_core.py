import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from core import compare, evaluate, selected, setups
from core_data import Bar, UNIVERSE, start, complete


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.day = date(2026, 3, 9)
        self.data = [Bar(start(self.day)+60*i, D(100), D(101), D(99), D(100),
                         D(10), D(1000)) for i in range(150)]
        self.data[15] = self.data[15]._replace(high=D(103), close=D(102))
        self.data[16] = self.data[16]._replace(opening=D(102), high=D(105), low=D(102),
                                               close=D(103))

    def test_universe_and_dst(self):
        self.assertEqual(set(UNIVERSE), {"QQQ","SPY","BTC"})
        self.assertEqual(start(self.day)-start(date(2026,3,8)), 86400)
        self.assertEqual(start(date(2026,3,8))-start(date(2026,3,7)), 82800)

    def test_exclude_incomplete_or_duplicate(self):
        self.assertTrue(complete(self.data,self.day))
        self.assertFalse(complete(self.data[:-1],self.day))
        self.data[25] = self.data[24]
        self.assertFalse(complete(self.data,self.day))

    def test_first_breakout_and_next_open(self):
        signals = list(setups(self.data))
        self.assertEqual(len({s["method"] for s in signals}),len(signals))
        signal = next(s for s in signals if s["method"]=="breakout")
        self.assertEqual(signal["index"],15)
        t = evaluate("SPY",self.data,signal)
        self.assertEqual((t["entry"],t["gross"],t["net"]),(102,2,D(2) - D(102+104) / 10000))
        self.assertEqual(evaluate("SPY",self.data,signal,1)["stamp"],t["stamp"]+60)

    def test_prefix(self):
        full = list(setups(self.data))
        for i in (15,16,17,18,119):
            self.assertEqual(list(setups(self.data[:i])),[s for s in full if s["index"] < i])

    def test_recalibration_filters(self):
        trade = dict(pair="SPY",method="breakout",regime="mixed")
        self.assertTrue(selected(trade))
        self.assertFalse(selected(dict(trade,regime="trend")))
        self.assertTrue(selected(dict(pair="QQQ",method="vwap",regime="trend")))
        self.assertFalse(selected(dict(pair="BTC",method="vwap",planned_cost=D(".251"))))

    def test_local_holdout(self):
        if not Path("data/iex").exists():
            self.skipTest("private local data absent")
        result = compare(Path("data"), "validation")
        self.assertEqual(result["coverage"],dict(SPY=61,QQQ=52,BTC=92))
        for p, n, net in [("SPY",41,"3.18"),("QQQ",24,"1.34"),("BTC",8,"-4.83")]:
            m=result["candidates"][p]["base"]
            self.assertEqual(m["n"],n)
            self.assertEqual(round(m["net"],2),D(net))
