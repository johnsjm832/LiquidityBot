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
        p.step(self.db, T+1)
        self.assertEqual([self.row(k)['rule'] for k in p.PRODUCTS],
                         ['sweep','retest','sweep','momentum'])
        for i, pair in enumerate(p.PRODUCTS):
            t = T+2+3*i
            quote(self.db,pair,t)
            p.step(self.db,t+1)
            r = self.row(pair)
            self.assertEqual(r['state'],'open')
            self.assertEqual(r['entry'],100.02)
            self.assertLessEqual(r['planned'],25)
            self.assertLessEqual(r['notional'],2500)
            quote(self.db,pair,t+1.5,110)
            p.step(self.db,t+2)
            self.assertEqual(self.row(pair)['reason'],'target')
        self.assertLess(p.budget(self.db,T+51)[2],D('.01'))
        self.assertEqual(p.budget(self.db,T+p.DAY)[2],100)

    def test_no_backdating_or_reuse(self):
        p.step(self.db,T+1)
        quote(self.db,BTC,T)
        quote(self.db,BTC,T+2,lag=2)
        quote(self.db,BTC,T+4,lag=6)
        p.step(self.db,T+5)
        self.assertEqual(self.row()['state'],'waiting')
        quote(self.db,BTC,T+6)
        p.step(self.db,T+14)
        self.assertEqual(self.row()['state'],'waiting')
        p.step(self.db,T+16)
        self.assertEqual(self.row()['state'],'expired')
        p.step(self.db,T+93)
        self.assertEqual(len(p.records(self.db,'1')),len(p.PRODUCTS))

    def test_stop_fires_when_server_clock_lags_exchange(self):
        # A quote whose exchange time is slightly ahead of receipt (server clock behind
        # the exchange) must still manage an open position, not be silently dropped.
        p.step(self.db, T+1)
        quote(self.db, SOL, T+6)
        p.step(self.db, T+8)
        self.assertEqual(self.row(SOL)['state'], 'open')
        stop = self.row(SOL)['stop']
        quote(self.db, SOL, T+20, stop-1, lag=-0.05)
        p.step(self.db, T+21)
        r = self.row(SOL)
        self.assertEqual(r['state'], 'closed')
        self.assertEqual(r['reason'], 'stop')

    def test_skew_does_not_extend_entry_age_or_allow_backdating(self):
        p.step(self.db,T+1)
        quote(self.db,BTC,T+.99,lag=-1)
        quote(self.db,BTC,T+2,lag=-2)
        p.step(self.db,T+7.1)
        self.assertEqual(self.row()['state'],'waiting')
        quote(self.db,BTC,T+8,lag=-.1)
        p.step(self.db,T+9)
        self.assertEqual(self.row()['at'],T+8)

    def test_restart_and_actual_bid_gap(self):
        p.step(self.db,T+1)
        quote(self.db,SOL,T+6)
        p.step(self.db,T+8)
        p.init_paper(self.db)
        quote(self.db,SOL,T+86,85)
        quote(self.db,SOL,T+91,115)
        p.step(self.db,T+93)
        r=self.row(SOL)
        self.assertTrue(r['gap'])
        self.assertEqual((r['exit'],r['reason']),(85,'stop'))
        self.assertAlmostEqual(r['net'],(85-100.02-.001*185.02)*r['units'])
        self.assertLess(p.budget(self.db,T+93)[2],0)
        p.step(self.db,T+101)
        self.assertEqual(self.row(SOL),r)

    def test_simultaneous_shared_limits(self):
        p.step(self.db,T+1)
        for pair in p.PRODUCTS:
            quote(self.db,pair,T+6)
        p.step(self.db,T+7)
        active, room, remaining=p.budget(self.db,T+7)
        self.assertEqual(active,{BTC, ETH})
        self.assertGreaterEqual(room,0)
        self.assertGreaterEqual(remaining,50)
        self.assertEqual(self.row(SOL)['state'],'portfolio limit')
        self.assertEqual(p.budget(self.db,T+p.DAY)[2],remaining)

    def test_timeout_needs_fresh_bid_and_journal(self):
        p.step(self.db,T+1)
        quote(self.db,ETH,T+6)
        p.step(self.db,T+7)
        p.step(self.db,T+3611)
        self.assertEqual(p.records(self.db,'bar=? AND pair=?',(T,ETH))[0]['state'],'open')
        quote(self.db,ETH,T+3616)
        p.step(self.db,T+3618)
        self.assertEqual(p.records(self.db,'bar=? AND pair=?',(T,ETH))[0]['reason'],'timeout')
        r=p.report(self.db,'pair=ETH-USD&bar='+str(T),T+3621,T+3618)
        self.assertEqual(r['trades'][0]['bar'],T)
        self.assertEqual(len(r['candles']),30)
        self.assertEqual(sum(x['n'] for x in r['stats']),1)

    def test_missing_btc_blocks_signals_and_late_backfill(self):
        self.db.execute('DELETE FROM crypto_minutes WHERE stamp=? AND product=?',(T-60,BTC))
        self.db.commit()
        p.step(self.db,T+2)
        self.assertFalse(p.records(self.db,'1'))
        p.step(self.db,T+480)
        self.assertTrue(all(self.row(k)['state']=='data gap' for k in p.PRODUCTS))
        p.step(self.db,T+3*p.BAR+500)
        self.assertEqual(len(p.records(self.db,'1')),2*len(p.PRODUCTS))

    def test_context_and_relative_strength(self):
        bars = p.history(self.db,ETH,T)
        self.assertEqual(p.decide(ETH,bars,bars,T,T+1)['state'],'lags BTC')
        btc = p.history(self.db,BTC,T)
        btc[-1]=p.Candle(100,101,88,90,15)
        self.assertEqual(p.decide(SOL,p.history(self.db,SOL,T),btc,T,T+1)['state'],'BTC down')
        self.assertEqual(p.context(btc)[0],'down')


if __name__ == '__main__':
    unittest.main()
