import sqlite3
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from btc_stream import init_crypto, SUBSCRIBE
from test_paper import T, BTC, seed, quote
import crypto_history
import live_bars
import paper
import timing


class Timing(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        init_crypto(self.db)
        paper.init_paper(self.db)
        self.feed=live_bars.Matches(BTC,T-20)

    def message(self, kind, t, tid, price=100):
        self.feed.receive(self.db,dict(type=kind,trade_id=tid,last_trade_id=tid,
            time=datetime.fromtimestamp(T+t,timezone.utc).isoformat(),price=price,size=.25),T+t+.1)

    def test_bar_rollover_and_duplicates(self):
        self.assertIn('matches',SUBSCRIBE)
        self.message('last_match',-15,10)
        self.message('match',-1,11)
        for i,price in enumerate([99,103,98,101]):
            self.message('match',i,12+i,price)
        self.message('match',3,15,110)
        self.message('match',60,16,120)
        self.assertFalse(self.db.execute('SELECT * FROM crypto_minutes').fetchall())
        self.message('heartbeat',61,16)
        self.assertEqual(self.db.execute('SELECT * FROM crypto_minutes').fetchall(),
                         [(T,BTC,99,103,98,101,1)])
        with patch('crypto_history.fetch',return_value=[[T,98,103,99,102,1]]):
            crypto_history.ingest(self.db,BTC,T,T+60)
        self.assertEqual(self.db.execute('SELECT c FROM crypto_minutes').fetchone()[0],102)
        self.assertEqual(self.db.execute('SELECT status FROM minute_audit').fetchone()[0],'corrected')

    def test_gaps_and_repair(self):
        self.message('last_match',-10,1)
        self.message('match',10,3)
        self.message('heartbeat',61,4)
        self.assertEqual(self.db.execute('SELECT status FROM minute_audit').fetchone()[0],'gap')
        self.assertFalse(self.db.execute('SELECT * FROM crypto_minutes').fetchall())
        with patch('crypto_history.fetch',return_value=[[T,98,103,99,102,1]]):
            crypto_history.ingest(self.db,BTC,T,T+60)
        self.assertEqual(self.db.execute('SELECT status FROM minute_audit').fetchone()[0],'repaired')

    def test_short_lived_cross(self):
        seed(self.db)
        paper.step(self.db,T+1)
        for offset,bid in [(2,100),(3,90),(4,101)]:
            quote(self.db,BTC,T+offset,bid)
        paper.step(self.db,T+4)
        r=paper.records(self.db,"state='closed'")[0]
        self.assertEqual((r['exit'],r['reason']),(90,'stop'))
        self.assertAlmostEqual(r['double_fee_net'],r['net']-r['costs'])
        self.assertAlmostEqual(r['entry_exchange'],T+1.9)

    def test_deadline(self):
        seed(self.db)
        paper.step(self.db,T+5)
        self.assertTrue(all(r['state']=='missed window' for r in paper.records(self.db,'1')))

    def test_floor_and_parallel_exit(self):
        for book in ('paper19','paper20'):
            row=dict(rate=.001,entry=100,distance=2,stop=98,units=1)
            timing.protect(row,T,102,book)
            if book=='paper20':
                self.assertAlmostEqual(row['stop']*.999,100.1)
            else:
                self.assertEqual(row['stop'],98)
            timing.protect(row,T+1,100.1,book)
            self.assertLess(row['cost_net'],0)

    def test_matched_only(self):
        with self.db:
            for book in ('paper18','paper19'):
                for i in range(3):
                    paper.save(self.db,dict(version=timing.VERSION,state='closed',pair=BTC,
                        bar=T-i*900,gap=i==1,net=5,spread_cost=1,double_fee_net=3),book)
            self.db.execute('DELETE FROM paper19 WHERE bar=?',(T-1800,))
        result=timing.diagnostics(self.db,T,paper.records,'paper18')
        self.assertEqual(result['matched'][0]['n'],1)
        self.assertEqual(result['stressed'],9)
        self.assertEqual(timing.distribution([1,2,3,4])['p95'],4)

    def test_minute_clock(self):
        seed(self.db)
        t=T+60
        with self.db:
            self.db.execute('INSERT INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',(T,BTC,100,112,100,111,99))
        paper.step(self.db,t+1,'paper20')
        row=paper.records(self.db,'pair=?',(BTC,),'paper20')[0]
        self.assertEqual((row['bar'],row['rule'],row['hold']),(t,'1m breakout',900))
        self.assertFalse(paper.records(self.db,'1'))

    def test_larger_clocks(self):
        for size,rule in [(5,'5m sweep'),(15,'15m retest'),(60,'1h breakout')]:
            with self.db:
                self.db.execute('DELETE FROM crypto_minutes')
                for i in range(6*size):
                    bar = i//size
                    o,h,l,c,v = (100,101,99,100,1)
                    if size==5 and bar==5:
                        l,c=98,101
                    if size==15 and bar>=4:
                        c,h=102,103
                    if size==60 and bar==5:
                        c,h,v=102,103,3
                    self.db.execute('INSERT INTO crypto_minutes VALUES (?,?,?,?,?,?,?)',
                                    (T-(6*size-i)*60,BTC,o,h,l,c,v))
            r=timing.candidate(self.db,BTC,T,'range')
            self.assertEqual(r['rule'],rule)
            self.assertEqual(timing.candidate(self.db,BTC,T,'down')['state'],'BTC down')

    def test_heartbeat_only_loss_blocks_close(self):
        self.message('last_match',-5,1)
        self.message('match',5,2)
        self.message('heartbeat',60.1,3)
        self.assertFalse(self.db.execute('SELECT * FROM crypto_minutes').fetchall())
        self.assertEqual(self.db.execute('SELECT status FROM minute_audit').fetchone()[0],'gap')
