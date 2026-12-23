import unittest
from datetime import date
from decimal import Decimal as D

from adaptive import choose, setups, simulate
from core_data import Bar, start
from engine import Policy


class Routing(unittest.TestCase):
    day = date(2026,1,5)

    def bars(self, last, prior=100, n=30):
        rows = []
        for i in range(n):
            o,h,l,c = ((100,102,98,100) if i<15 else
                       (prior,prior+1,prior-1,prior) if i<n-5 else last)
            v = D(i+1)
            rows.append(Bar(start(self.day)+60*i,D(o),D(h),D(l),D(c),v,v*D(c)))
        return rows

    def test_routing(self):
        b = self.bars((102,105,101,104),103)
        self.assertEqual(set(setups('QQQ',b)),{'retest','momentum'})
        self.assertEqual(choose('QQQ',b)[0],'retest')
        self.assertIsNone(choose('SPY',b))
        self.assertIsNone(choose('SPCX',b))
        self.assertIsNone(choose('QQQ',b[:-1]))
        self.assertEqual(choose('SPY',self.bars((98,101,97,100),n=45))[0],'sweep')
        self.assertEqual(choose('SPY',self.bars((98,100,98,99),101,60))[0],'reversion')

    def test_short_and_gap(self):
        b = self.bars((98,99,95,96),97)
        full = b+self.bars((98,99,95,96),97,60)[30:]
        seen, trades, rejected = simulate(self.day,'QQQ',full,Policy())
        self.assertEqual(seen,[('retest',30,-1)])
        self.assertFalse(trades)
        self.assertEqual(rejected['short_disabled'],1)
        self.assertEqual(len(simulate(self.day,'QQQ',full,Policy(allow_short=True))[1]),1)
        self.assertFalse(simulate(self.day,'QQQ',full[:25]+full[26:],Policy())[0])
