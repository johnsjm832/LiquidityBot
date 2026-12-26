import sqlite3
import unittest
from decimal import Decimal as D

import paper as p
from btc_stream import init_crypto, record

T = 20000*p.DAY + 12*3600
BTC, ETH, ZEC, SOL = p.RULES


def seed(db, t=T):
    normal = p.Candle(100, 101, 99, 100, 15)
    with db:
        for pair in p.PRODUCTS:
            bars = [normal]*6
            if pair in (BTC, ZEC):
                bars[-1] = p.Candle(100, 101, 98, 100, 15)
            if pair == ETH:
                bars[-2] = p.Candle(100, 103, 100, 102, 15)
                bars[-1] = p.Candle(102, 104, 101, 103, 15)
            if pair == SOL:
                bars[-1] = p.Candle(100, 106, 99, 105, 45)
            for i, b in enumerate(bars):
                for j in range(15):
                    db.execute('INSERT INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',
                               (t-5400+i*900+j*60, pair, b.o,b.h,b.l,b.c,b.v/15))


def quote(db, pair, stamp, bid=100, lag=.1):
    record(db,pair,dict(sequence=int(stamp),received=stamp,exchange=stamp-lag,
                        price=bid,size=1,bid=bid,ask=bid+.02))


class Paper(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        init_crypto(self.db)
        p.init_paper(self.db)
        seed(self.db)

    def row(self, pair=BTC):
        return p.records(self.db, 'pair=? ORDER BY bar DESC', (pair,))[0]

    def test_each_product_has_forward_path(self):
        p.step(self.db, T+90)
        self.assertEqual([self.row(k)['rule'] for k in p.PRODUCTS],
                         ['sweep','retest','momentum'])
        for i, pair in enumerate(p.PRODUCTS):
            t = T+95+10*i
            quote(self.db,pair,t)
            p.step(self.db,t+1)
            r = self.row(pair)
            self.assertEqual(r['state'],'open')
            self.assertEqual(r['entry'],100.02)
            self.assertLessEqual(r['planned'],25)
            self.assertLessEqual(r['notional'],2500)
            quote(self.db,pair,t+5,110)
            p.step(self.db,t+6)
            self.assertEqual(self.row(pair)['reason'],'target')
        self.assertAlmostEqual(float(p.budget(self.db,T+140)[2]),25,places=5)
        self.assertEqual(p.budget(self.db,T+p.DAY)[2],100)

    def test_no_backdating_or_reuse(self):
        p.step(self.db,T+120)
        quote(self.db,BTC,T+119)
        quote(self.db,BTC,T+121,lag=2)
        quote(self.db,BTC,T+130,lag=6)
        p.step(self.db,T+135)
        self.assertEqual(self.row()['state'],'waiting')
        quote(self.db,BTC,T+140)
        p.step(self.db,T+160)
        self.assertEqual(self.row()['state'],'waiting')
        p.step(self.db,T+181)
        self.assertEqual(self.row()['state'],'expired')
        p.step(self.db,T+182)
        self.assertEqual(len(p.records(self.db,'1')),len(p.PRODUCTS))

    def test_restart_and_actual_bid_gap(self):
        p.step(self.db,T+90)
        quote(self.db,SOL,T+95)
        p.step(self.db,T+97)
        p.init_paper(self.db)
        quote(self.db,SOL,T+175,85)
        quote(self.db,SOL,T+180,115)
        p.step(self.db,T+182)
        r=self.row(SOL)
        self.assertTrue(r['gap'])
        self.assertEqual((r['exit'],r['reason']),(85,'stop'))
        self.assertAlmostEqual(r['net'],(85-100.02-.001*185.02)*r['units'])
        self.assertLess(p.budget(self.db,T+182)[2],0)
        p.step(self.db,T+190)
        self.assertEqual(self.row(SOL),r)

    def test_simultaneous_shared_limits(self):
        p.step(self.db,T+90)
        for pair in p.PRODUCTS:
            quote(self.db,pair,T+95)
        p.step(self.db,T+96)
        active, room, remaining=p.budget(self.db,T+96)
        self.assertEqual(active,{BTC, ETH})
        self.assertGreaterEqual(room,0)
        self.assertGreaterEqual(remaining,50)
        self.assertEqual(self.row(SOL)['state'],'portfolio limit')
        self.assertEqual(p.budget(self.db,T+p.DAY)[2],remaining)

    def test_timeout_needs_fresh_bid_and_journal(self):
        p.step(self.db,T+90)
        quote(self.db,ETH,T+95)
        p.step(self.db,T+96)
        p.step(self.db,T+3700)
        self.assertEqual(self.row(ETH)['state'],'open')
        quote(self.db,ETH,T+3705)
        p.step(self.db,T+3707)
        self.assertEqual(self.row(ETH)['reason'],'timeout')
        r=p.report(self.db,'pair=ETH-USD&bar='+str(T),T+3710,T+3707)
        self.assertEqual(r['trades'][0]['bar'],T)
        self.assertEqual(len(r['candles']),30)
        self.assertEqual(sum(x['n'] for x in r['stats']),1)

    def test_missing_btc_blocks_signals_and_late_backfill(self):
        self.db.execute('DELETE FROM crypto_minutes WHERE stamp=? AND product=?',(T-60,BTC))
        self.db.commit()
        p.step(self.db,T+60)
        self.assertFalse(p.records(self.db,'1'))
        p.step(self.db,T+480)
        self.assertTrue(all(self.row(k)['state']=='data gap' for k in p.PRODUCTS))
        p.step(self.db,T+3*p.BAR+500)
        self.assertEqual(len(p.records(self.db,'1')),2*len(p.PRODUCTS))

    def test_context_and_relative_strength(self):
        bars = p.history(self.db,ETH,T)
        self.assertEqual(p.decide(ETH,bars,bars,T,T+90)['state'],'lags BTC')
        btc = p.history(self.db,BTC,T)
        btc[-1]=p.Candle(100,101,88,90,15)
        self.assertEqual(p.decide(SOL,p.history(self.db,SOL,T),btc,T,T+90)['state'],'BTC down')
        self.assertEqual(p.context(btc)[0],'down')


if __name__ == '__main__':
    unittest.main()
