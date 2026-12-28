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

    def test_confirmation_and_independent_clocks(self):
        with self.db:
            self.db.execute("UPDATE crypto_minutes SET h=102,c=101.5,v=20 WHERE product=? AND stamp=?", (BTC,T-60))
            self.db.execute("INSERT INTO crypto_minutes VALUES(?,?,?,?,?,?,?)",(T,BTC,90,150,50,90,500))
        for book, expected in [('paper23','needs joint uptrend'),('paper23raw','waiting'),('paper23hour','data gap')]:
            paper.step(self.db, T+1, book)
            paper.step(self.db, T+6, book)
            r = paper.records(self.db,'pair=?',(BTC,),book)[0]
            self.assertEqual(r['state'], expected)
        with self.db:
            self.db.executemany("INSERT INTO crypto_minutes VALUES(?,?,?,?,?,?,?)",
                                [(T-i*60,BTC,100,101,99,100,1) for i in range(91,361)])
        frames = paper.higher_bars(self.db,BTC,T,'paper23hour')
        self.assertEqual(len(frames),6)
        self.assertEqual(frames[-1].c,101.5)
        r = dict(btc='range',regime='range')
        challengers.breakout(r,frames,'paper23hour')
        self.assertEqual((r['rule'],r['state'],r['hold']),('1h breakout','waiting',7200))
        with self.db:
            self.db.execute('UPDATE crypto_minutes SET v=0 WHERE stamp=? AND product=?',(T-360*60,BTC))
        self.assertFalse(paper.higher_bars(self.db,BTC,T,'paper23hour'))

    def test_confirmed_trade_and_report(self):
        with self.db:
            self.db.execute("UPDATE crypto_minutes SET h=105,c=104,v=20 WHERE product=? AND stamp=?", (BTC,T-60))
        paper.research_cycle(self.db,{},T+1)
        quote(self.db,BTC,T+2,104)
        paper.research_cycle(self.db,{},T+3)
        for book in ('paper23','paper23raw'):
            trade = paper.records(self.db,"state='open'",book=book)[0]
            self.assertEqual((trade['rule'],trade['hold']), ('15m breakout',7200))
        info = paper.report(self.db,'build=23',T+65,0,{'paper23':T+64})
        self.assertEqual((info['period'],info['bar'],len(info['positions'])),(900,T,1))
        self.assertEqual({x['rule'] for x in info['stats']},{'15m breakout'})

    def test_trials_follow_after_close_without_reserving_risk(self):
        with self.db:
            self.db.execute("UPDATE crypto_minutes SET h=105,c=104,v=20 WHERE product=? AND stamp=?", (BTC,T-60))
        paper.step(self.db,T+1,'paper21')
        quote(self.db,BTC,T+2,104)
        quote(self.db,BTC,T+4,120)
        paper.step(self.db,T+5,'paper21')
        self.assertFalse(paper.budget(self.db,T+6,'paper21')[0])
        paper.init_paper(self.db)
        quote(self.db,BTC,T+14403,95)
        paper.research_cycle(self.db,{},T+14404)
        d = paper.report(self.db,'build=21',T+14405,0)
        trade = d['trades'][0]
        self.assertEqual(trade['reason'],'target')
        self.assertAlmostEqual(trade['mfe'],(120-104.02)*trade['units'])
        self.assertAlmostEqual(trade['mae'],-.02*trade['units'])
        arms = trade['alternatives']
        self.assertEqual(arms['4h']['reason'],'stop')
        self.assertTrue(arms['1h']['gap'])
        self.assertEqual(arms['volatility']['exit'],120)
        self.assertEqual({x['name'] for x in d['trials'] if x['n']},{'volatility','structure','trail'})
        self.assertEqual(sum(x['gaps'] for x in d['trials']),3)

    def test_trial_precedence_restart_and_independent_clocks(self):
        import trial24
        import json
        row = dict(pair=BTC,bar=T,entry=100,entry_bid=99.99,at=T,last=T,exchange=T-.1,
                   rate=.001,units=2,distance=1,stop=99,hold=7200,target=102,
                   support=99.75,range15=1,gap=False)
        with self.db:
            trial24.start(self.db,row,'paper21')
        trial = json.loads(self.db.execute('SELECT payload FROM exit_trials').fetchone()[0])
        quotes = [(T+1,T-.1,90,91),(T+2,T+1,99.7,99.8),(T+3,T+2,101.6,101.7),
                  (T+4,T+3,100.5,100.6)]
        trial24.advance(trial,quotes,60)
        arms = trial['arms']
        self.assertEqual(arms['structure']['exit'],99.7)
        self.assertEqual(arms['volatility']['reason'],'target')
        self.assertEqual(arms['trail']['exit'],100.5)
        self.assertAlmostEqual(arms['trail']['net'],1-.401)
        self.assertAlmostEqual(arms['trail']['mae'],-.6)
        self.assertNotIn('out',arms['1h'])
        trial24.advance(trial,[(T+i,T+i-.1,100,100.1) for i in range(60,14401,60)],60)
        for h in [1,2,4]:
            arm = arms[f'{h}h']
            self.assertFalse(arm['gap'])
            self.assertEqual((arm['out'],arm['reason']),(T+3600*h,'timeout'))
