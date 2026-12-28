import unittest
import sqlite3
from test_paper import seed, quote, T, BTC, ZEC
import flex
import paper as p
from btc_stream import init_crypto, PRODUCTS

TAO = flex.TAO
BOOK = 'paper19'


class Adaptive(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        init_crypto(self.db)
        p.init_paper(self.db)
        seed(self.db)
        with self.db:
            for i in range(90):
                o,h,l,c = (100,101,99,100)
                if 60 <= i < 75:
                    h = 103
                if i >= 75:
                    o,h,l,c = (99,100,98,100)
                self.db.execute('INSERT INTO crypto_minutes VALUES (?,?,?,?,?,?,?)',
                                (T-5400+60*i,TAO,o,h,l,c,1))

    def row(self):
        return p.records(self.db,'pair=?',(TAO,),BOOK)[0]

    def test_tao_signal_and_independent_budgets(self):
        self.assertIn(ZEC,PRODUCTS)
        self.assertIn(TAO,PRODUCTS)
        p.step(self.db,T+1)
        p.step(self.db,T+1,BOOK)
        self.assertEqual(self.row()['state'],'waiting')
        self.assertEqual(self.row()['rule'],'reclaim')
        self.assertEqual(self.row()['signal_version'],flex.TAO_VERSION)
        self.assertNotIn('signal_version',p.records(self.db,'pair=?',(BTC,),BOOK)[0])
        self.assertEqual(self.row()['adjustment'],0)
        quote(self.db,TAO,T+6,98)
        p.step(self.db,T+7,BOOK)
        self.assertEqual(self.row()['state'],'open')
        self.assertEqual(p.budget(self.db,T+7)[2],100)
        self.assertLess(p.budget(self.db,T+7,BOOK)[2],100)
        quote(self.db,TAO,T+11,100.7)
        p.step(self.db,T+12,BOOK)
        self.assertGreater(self.row()['stop'],self.row()['entry'])
        quote(self.db,TAO,T+16,98)
        p.step(self.db,T+17,BOOK)
        self.assertEqual(self.row()['reason'],'trail')
        self.assertEqual(len(p.records(self.db,'1',book=BOOK)),4)

    def test_zec_control_only(self):
        p.step(self.db,T+1)
        p.step(self.db,T+1,BOOK)
        self.assertFalse(p.records(self.db,'pair=?',(ZEC,),BOOK))
        quote(self.db,ZEC,T+6)
        p.step(self.db,T+7)
        row=p.records(self.db,'pair=?',(ZEC,))[0]
        self.assertEqual((row['state'],row['rule']),('open','sweep'))
        self.assertAlmostEqual(row['target']-row['entry'],2*row['distance'])
        quote(self.db,ZEC,T+16,100+row['distance']*1.5)
        p.step(self.db,T+17)
        self.assertEqual(p.records(self.db,'pair=?',(ZEC,))[0]['stop'],row['stop'])
        quote(self.db,ZEC,T+3606)
        p.step(self.db,T+3607)
        self.assertEqual(p.records(self.db,'pair=?',(ZEC,))[0]['reason'],'timeout')

    def test_zec_momentum(self):
        bars=p.history(self.db,'SOL-USD',T)
        row=p.decide(ZEC,bars,p.history(self.db,BTC,T),T,T+1)
        self.assertEqual((row['state'],row['rule']),('waiting','momentum'))

    def test_coverage_and_no_future_bars(self):
        self.db.execute("DELETE FROM crypto_minutes WHERE product=? AND stamp<?",(TAO,T-87*60))
        self.db.execute('INSERT INTO crypto_minutes VALUES (?,?,?,?,?,?,?)',(T,TAO,1,2,1,2,1))
        f=flex.frames(self.db,TAO,T)
        self.assertEqual((f[-1],f[2].c),(87,100))
        self.db.execute("DELETE FROM crypto_minutes WHERE product=? AND stamp=?",(TAO,T-240))
        self.assertIsNone(flex.frames(self.db,TAO,T))

    def test_historical_scores_are_limited(self):
        f=flex.frames(self.db,TAO,T)
        def adjustment(n):
            return flex.evaluate(TAO,f,'range','range',0,0,lambda *args:[20]*n)['adjustment']
        self.assertEqual(adjustment(19),0)
        self.assertEqual(adjustment(20),5)

    def test_build_selection(self):
        with self.assertRaises(ValueError):
            p.report(self.db,'build=unknown',T,T)
        r=p.report(self.db,'build=19&pair=TAO-USD',T,T)
        self.assertEqual(r['pairs'],[pair for pair in PRODUCTS if pair!=ZEC])

    def test_exit_horizons_and_limited_upside(self):
        f = flex.frames(self.db,TAO,T)
        def evaluate(f,regime):
            return flex.evaluate(TAO,f,regime,'range',.01,0,lambda *a:[])
        self.assertEqual(evaluate(f,'up')['hold'],5400)
        self.assertEqual(evaluate(f,'range')['hold'],3600)
        f[0][0] = p.Candle(100,111,99,100,1)
        f[0][1] = p.Candle(100,111,99,100,1)
        f[0][-2] = p.Candle(100,107,100,100,1)
        self.assertEqual(evaluate(f,'up')['hold'],1800)
        row = dict(pair=TAO, distance=2, ceiling=101)
        p.enter(self.db,row,(T,T-.1,100,100.02),T,BOOK)
        self.assertEqual(row['state'],'limited upside')

    def test_legacy_history_separated(self):
        with self.db:
            for i in range(20):
                p.save(self.db,dict(bar=T-900*(i+1),pair=TAO,state='closed',rule='reclaim',
                                    regime='range',volatility='expanding',out=T-10-i*900,
                                    gap=False,net=-10,planned=10),BOOK)
        p.step(self.db,T+1,BOOK)
        row = p.records(self.db,'bar=? AND pair=?',(T,TAO),BOOK)[0]
        self.assertEqual((row['prior_n'],row['adjustment']),(0,0))
        report = p.report(self.db,'build=19&pair=TAO-USD',T+1,T)
        self.assertEqual({s['signal_version']:(s['n'],s['net']) for s in report['stats']
                          if s['pair']==TAO}, {flex.TAO_VERSION:(0,0),'legacy':(20,-200)})
        self.assertTrue(all('signal_version' not in r for r in report['trades']))

    def test_actual_history_filter(self):
        with self.db:
            for i in range(22):
                p.save(self.db,dict(bar=T-900*(i+1), pair=TAO, state='closed', rule='reclaim',
                                    signal_version=flex.TAO_VERSION,
                                    regime='range', volatility='expanding', out=T+10 if i==0 else T-i*900,
                                    gap=i==1, net=-10, planned=10),BOOK)
        p.step(self.db,T+1,BOOK)
        row=p.records(self.db,'bar=? AND pair=?',(T,TAO),BOOK)[0]
        self.assertEqual(row['prior_n'],20)
        self.assertEqual(row['adjustment'],-5)
