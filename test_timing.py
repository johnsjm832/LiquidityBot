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

    def test_streamed_candle_survives_early_incomplete_rest(self):
        # Stream a correct candle, then let an early (recent, unsettled) REST overlap
        # disagree: the good streamed candle must stay until REST actually settles it.
        self.message('last_match',-15,10)
        self.message('match',-1,11)
        for i,price in enumerate([99,103,98,101]):
            self.message('match',i,12+i,price)
        self.message('match',60,16,120)
        self.message('heartbeat',61,16)
        self.assertEqual(self.db.execute('SELECT * FROM crypto_minutes').fetchall(),
                         [(T,BTC,99,103,98,101,1)])
        # incomplete overlap seen while the minute is still recent (unsettled)
        live_bars.reconcile(self.db, [(T,BTC,99,103,98,103,1)], now=T+150)
        self.assertEqual(self.db.execute('SELECT c,status FROM crypto_minutes '
            'JOIN minute_audit USING(stamp,product)').fetchone(),(101,'stream'))
        # Once the minute is old enough to settle, a disagreeing read is accepted.
        live_bars.reconcile(self.db, [(T,BTC,99,103,98,102,1)], now=T+live_bars.SETTLE+120)
        self.assertEqual(self.db.execute('SELECT c,status FROM crypto_minutes '
            'JOIN minute_audit USING(stamp,product)').fetchone(),(102,'corrected'))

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

    def test_read_only_six_bars_of_longest_due_clock(self):
        self.db.executemany('INSERT INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',
            [(T+i*60,BTC,100,101,99,100,1) for i in range(-360,61)])
        for size in (1,5,15,60):
            with self.subTest(size=size):
                bar = T+size*60
                stamps = []
                def track(cursor,row):
                    stamps.append(row[0])
                    return row
                self.db.row_factory = track
                self.assertEqual(timing.candidate(self.db,BTC,bar,'up'),dict(state='no setup'))
                self.assertEqual(stamps,list(range(bar-6*size*60,bar,60)))

    def test_gap_blocks_only_the_clocks_that_need_it(self):
        self.db.executemany('INSERT INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',
            [(T-i*60,BTC,100,101,99,100,1) for i in range(2,361) if i!=7])
        self.db.execute('INSERT INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',
                        (T-60,BTC,100,103,99,102,5))
        row = timing.candidate(self.db,BTC,T,'up')
        self.assertEqual(row['rule'],'1m breakout')
        self.assertEqual(timing.candidate(self.db,BTC,T,'down')['state'],'BTC down')
        self.db.execute('UPDATE crypto_minutes SET v=0 WHERE stamp=?',(T-6*60,))
        self.assertEqual(timing.candidate(self.db,BTC,T,'up'),dict(state='no setup'))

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

    def test_rest_first_then_revision_and_reversion(self):
        row = (T,BTC,100,105,98,104,1)
        with self.db:
            self.db.execute('INSERT INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',row)
        self.message('last_match',-15,10)
        self.message('match',-1,11)
        for i,price in enumerate([100,105,98,101]):
            self.message('match',i,12+i,price)
        self.message('heartbeat',61,15)
        def check(close,status):
            self.assertEqual(self.db.execute('SELECT c,status FROM crypto_minutes '
                'JOIN minute_audit USING(stamp,product)').fetchone(),(close,status))
        check(101,'stream')
        original = (*row[:5],101,1)
        live_bars.reconcile(self.db,[original],T+70)
        check(101,'confirmed')
        live_bars.reconcile(self.db,[row],T+659)
        check(101,'stream')
        live_bars.reconcile(self.db,[row],T+660)
        check(104,'corrected')
        live_bars.reconcile(self.db,[original],T+900)
        check(101,'confirmed')
        changes = self.db.total_changes
        live_bars.reconcile(self.db,[original],T+1200)
        self.assertEqual(changes,self.db.total_changes)

    def test_valid_tao_repair_immediately_usable_and_revisable(self):
        seed(self.db)
        tao = paper.flex.TAO
        with self.db:
            self.db.execute("""INSERT INTO crypto_minutes SELECT stamp,?,o,h,l,c,v
                FROM crypto_minutes WHERE product=? AND stamp<?""",(tao,BTC,T-60))
            self.db.execute("INSERT INTO minute_audit(stamp,product,status) VALUES(?,?,'gap')",
                            (T-60,tao))
            row = (T-60,tao,99,103,98,100)
            live_bars.reconcile(self.db,[(*row,0)],T+1)
            self.assertEqual(self.db.execute("SELECT status FROM minute_audit").fetchone(),('gap',))
            live_bars.reconcile(self.db,[(*row,1)],T+1)
        paper.step(self.db,T+2,'paper19')
        decision = paper.records(self.db,'pair=?',(tao,),'paper19')[0]
        self.assertEqual((decision['minutes'],decision['source']),(90,'repaired'))
        live_bars.reconcile(self.db,[(*row,2)],T+60)
        self.assertEqual(self.db.execute('SELECT v FROM crypto_minutes WHERE product=? AND stamp=?',
                         (tao,T-60)).fetchone(),(2,))
        self.assertEqual(paper.records(self.db,'pair=?',(tao,),'paper19')[0],decision)

    def test_no_write_lock_on_idle_paper_books(self):
        for book in paper.BOOKS+paper.challengers.BOOKS:
            self.assertTrue(paper.due(self.db,book,T+6))
            paper.step(self.db,T+6,book)
            self.assertFalse(paper.due(self.db,book,T+7))
            self.assertTrue(paper.due(self.db,book,T+paper.interval(book)))

    def test_projected_diagnostics_preserve_windows_and_trade_arithmetic(self):
        start = T-86400
        with self.db:
            for bar, state, extra in [
                    (start-60,'closed',{}), (start,'data gap',{}),
                    (T-120,'closed',dict(regime='range',seen=T-119.75,at=T-118.75,
                                         net=1.234567891234567,spread_cost=.045,double_fee_net=-2.34)),
                    (T-60,'open',dict(regime='up',seen=T-59.25,at=T-57.25)),
                    (T,'expired',dict(version='legacy'))]:
                row = dict(pair=BTC,bar=bar,state=state,version=timing.VERSION)
                row.update(extra)
                paper.save(self.db,row,'paper20')
            for i,status in enumerate(['confirmed','stream','corrected','repaired','empty','gap']):
                self.db.execute("INSERT INTO minute_audit(stamp,product,delay,status) VALUES(?,?,?,?)",
                                (start+i*60,BTC,i+.5,status))
        result = timing.diagnostics(self.db,T,paper.records,'paper20')
        self.assertEqual((result['closed'],result['missed'],result['repairs']),(1,1,2))
        self.assertEqual(result['decision'],timing.distribution([.25,.75]))
        self.assertEqual(result['fill'],timing.distribution([1.25,2.75]))
        self.assertEqual(result['close'],timing.distribution([.5,1.5,2.5]))
        self.assertEqual((result['net'],result['stressed'],result['spreads']),
                         (1.234567891234567,-2.34,.045))
