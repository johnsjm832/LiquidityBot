import sqlite3
import unittest
from decimal import Decimal as D

import challengers
import paper
from btc_stream import init_crypto
from test_paper import BTC, T, seed, quote


class Forward(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        init_crypto(self.db)
        paper.init_paper(self.db)
        seed(self.db)

    def test_hurdle(self):
        for distance, ok in [(.22, False), (.23, True)]:
            row = dict(distance=distance)
            self.assertEqual(challengers.clears_costs(row, 99.99, 100, D('.001')), ok)
            self.assertAlmostEqual(row['hurdle_bp'], 22 + distance / 10)

    def test_control_unchanged(self):
        for book in ('paper20', 'paper21'):
            row = dict(pair=BTC, bar=T, seen=T+1, distance=.15, state='waiting')
            paper.enter(self.db, row, (T+2,T+1.9,99.99,100), T+2, book)
            self.assertEqual(row['state'], 'open' if book=='paper20' else 'range below costs')

    def test_independent_worker(self):
        beat = {}
        with self.db:
            self.db.execute("UPDATE crypto_minutes SET h=103,c=102,v=20 WHERE product=? AND stamp=?", (BTC,T-60))
        paper.step(self.db, T+1, 'paper20')
        original = paper.records(self.db,'1',book='paper20')
        paper.research_cycle(self.db, beat, T+1)
        quote(self.db, BTC, T+2)
        paper.research_cycle(self.db, beat, T+3)
        self.assertEqual(original, paper.records(self.db,'1',book='paper20'))
        self.assertEqual(paper.budget(self.db,T+3,'paper20')[0],set())
        self.assertEqual(paper.budget(self.db,T+3,'paper21')[0],{BTC})
        paper.init_paper(self.db)
        quote(self.db, BTC, T+4, 104)
        quote(self.db, BTC, T+5, 100)
        paper.research_cycle(self.db, beat, T+6)
        result = paper.report(self.db,'build=21',T+7,0,beat)
        self.assertEqual(result['beat'], T+6)
        trade = result['trades'][0]
        self.assertEqual((trade['rate'],trade['reason']),(.001,'trail'))
        self.assertAlmostEqual(trade['costs'],.001*(trade['entry']+trade['exit'])*trade['units'])

    def test_regimes(self):
        bars = paper.history(self.db, BTC, T)
        def result(rule, local, btc, candles=bars):
            row = dict(state='waiting', rule=rule, regime=local, btc=btc)
            challengers.route(row, candles)
            return row['state']
        for rule in ('1m breakout','15m retest','1h breakout'):
            self.assertEqual(result(rule,'up','up'), 'waiting')
            self.assertEqual(result(rule,'range','up'), 'needs joint uptrend')
            self.assertEqual(result(rule,'up','range'), 'needs joint uptrend')
        self.assertEqual(result('5m sweep','range','range'), 'waiting')
        self.assertEqual(result('5m sweep','range','up',bars[::-1]), 'needs expanding range')
        self.assertEqual(result('5m sweep','down','up'), 'downtrend')
        self.assertEqual(result('5m sweep','range','down'), 'downtrend')

    def test_filter_only_in_22(self):
        with self.db:
            self.db.execute("UPDATE crypto_minutes SET h=102,c=101.5,v=20 WHERE product=? AND stamp=?", (BTC,T-60))
        paper.research_cycle(self.db, {}, T+1)
        for book, expected in [('paper21','waiting'),('paper22','needs joint uptrend')]:
            r = paper.records(self.db,'pair=?',(BTC,),book)[0]
            self.assertEqual((r['rule'],r['state']),('1m breakout',expected))
