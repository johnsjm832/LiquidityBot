import sqlite3
import unittest
from types import SimpleNamespace
import tempfile

import benchmark25 as bench
import paper
import telemetry
from btc_stream import init_crypto
from test_paper import BTC, ETH, T, quote

DAY = bench.DAY


class Benchmarks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = folder.name+'/forward.db'
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        init_crypto(self.db)
        paper.init_paper(self.db)

    def mark(self, bar, pair=BTC, btc='up', bid=100, ask=101):
        with self.db:
            self.db.execute('INSERT INTO marks25 VALUES(?,?,?,?,?,?)',(bar,pair,btc,bid,ask,bar+6))

    def test_capture_clock_missing_no_rewrite(self):
        beat = {}
        bench.capture(self.db,T-50,beat,paper.records)
        with self.db:
            paper.save(self.db,dict(bar=T,pair=BTC,btc='up',state='no setup'),'paper20')
        for i,b in [(4,80),(5.05,87),(7,99),(8,97),(20,95)]:
            quote(self.db,BTC,T+i,b)
        bench.capture(self.db,T+19,beat,paper.records)
        self.assertIsNone(self.db.execute('SELECT * FROM marks25').fetchone())
        bench.capture(self.db,T+20,beat,paper.records)
        bench.capture(self.db,T+21,{},paper.records)
        self.assertEqual(self.db.execute('SELECT * FROM marks25').fetchall(),[(T,BTC,'up',99,99.02,T+7)])
        self.assertEqual(beat['start'],T)

    def test_matched_control_and_censoring(self):
        entries = [dict(pair=BTC,btc='up',bar=t) for t in (T,T+DAY,T+2*DAY,T+3*DAY)]
        for t,pair,trend,bid in [(T,BTC,'up',101),(T+DAY,BTC,'range',120),
                                 (T+DAY,ETH,'up',125),(T+DAY+60,BTC,'up',140),
                                 (T+2*DAY,BTC,'up',105),(T+3*DAY,BTC,'up',160)]:
            self.mark(t,pair,trend)
            self.mark(t+7200,pair,trend,bid,bid+1)
        def run():
            return bench.matched(self.db,entries,T,T+3*DAY,.001)
        result = run()
        self.assertEqual(result,run())
        self.assertEqual((result['n'],result['unmatched'],result['missing'],result['pending']),(1,1,1,1))
        self.assertAlmostEqual(result['random'],-20)
        self.assertAlmostEqual(result['signal'],(4-.206)/101*10000)

    def test_common_passive_and_realized_metrics(self):
        for pair in bench.COMMON:
            self.mark(T,pair)
            self.mark(T+60,pair,bid=101)
        self.mark(T+120,BTC,bid=110,ask=110)
        passive = bench.passive(self.db,T,T+180,.001)
        self.assertEqual((passive['start'],passive['end']),(T,T+60))
        self.assertAlmostEqual(passive['bp'],-20)
        results = bench.summarize([dict(out=t,pair=BTC,net=n,costs=1,spread_cost=.2,gap=False)
                                   for t,n in [(2,-3),(1,5),(3,-4),(4,2)]])
        self.assertEqual([results[k] for k in ('drawdown','factor','net','gross','stressed')],[7,1,0,4,-4])
        self.assertIsNone(bench.summarize([])['factor'])

    def test_new_cohort_and_scoreboard(self):
        bench.capture(self.db,T-30,{},paper.records)
        with self.db:
            for i in (-60,0,DAY*15):
                paper.save(self.db,dict(bar=T+i,pair=BTC,state='closed',btc='up',out=T+i+10,
                           net=5,costs=2,spread_cost=.1,gap=False),'paper20')
        score = bench.report(self.db,'paper20',T+16*DAY,paper.records,('paper20','paper21'),.001)
        self.assertEqual([r['n'] for r in score['portfolios']],[2,0])
        self.assertEqual((score['recent']['n'],score['history']['n']),(1,1))

    def test_worker_diagnostics(self):
        app = SimpleNamespace(db=self.path, research_beat={}, paper_beat={'at':T}, ws_beats={},
                              heartbeat={'at':T}, status={})
        health, metrics = telemetry.sample(app,T,T-200)
        self.assertIn('paper23 worker stale',health['alerts'])
        self.assertIn('Benchmark sampling stale',health['alerts'])
        self.assertEqual(next(r for r in metrics if r.get('book')=='paper23hour')['absent'],3)

    def test_quote_audit_boundaries_pagination_and_retention(self):
        trade = dict(bar=T,pair=BTC,at=T+2,last=T+5,out=T+5,quote_count=3,
                     state='closed',net=1,planned=5)
        with self.db:
            paper.save(self.db,trade,'paper20')
            self.db.executemany("INSERT INTO fast_quotes VALUES(?,?,?,?,?)",
                                [(T+i/1000,BTC,T+i/1000-.1,99,100) for i in range(1000,5002)])
            bench.archive(self.db,T+20,('paper20',))
            bench.archive(self.db,T+21,('paper20',))
        first = paper.report(self.db,f'build=20&bar={T}&tape=1',T+30,0)
        self.db.rollback()
        self.assertEqual((first['rows'][0][0],first['after']),(T+2,T+2.999))
        second = bench.tape(self.db,trade,first['after'])
        self.assertEqual(second['rows'][0][0],T+3)
        self.assertEqual(self.db.execute('SELECT count(*) FROM tape25').fetchone()[0],3001)
        with self.assertRaises(ValueError):
            bench.tape(self.db,trade,float('nan'))
        with self.db:
            bench.archive(self.db,T+8*DAY,('paper20',))
        self.assertEqual(bench.tape(self.db,trade,0)['rows'],[])

    def tick(self, seq, second, exchange, bid):
        from btc_stream import record
        record(self.db,BTC,dict(sequence=seq,received=T+second,exchange=T+exchange,
                                price=bid,size=1,bid=bid,ask=bid+.02))

    def waiting(self):
        return dict(bar=T,seen=T+1,pair=BTC,rule='1m breakout',distance=1,state='waiting',
                    hold=900,range15=1,support=95,version=paper.timing.VERSION)

    def test_skew_reversal_restart_and_shared_evidence(self):
        import json
        from trial24 import follow
        books = ('paper20','paper21')
        self.tick(1,2,1.95,100)
        self.tick(2,3,4.90,100.25)
        for book in books:
            with self.db:
                paper.advance(self.db,self.waiting(),T+3,book)
        paper.init_paper(self.db)
        self.tick(3,3.5,3.45,98)
        self.tick(4,4,3.95,104)
        for book in books:
            with self.db:
                row = paper.records(self.db,"state='open'",book=book)[0]
                paper.advance(self.db,row,T+4,book)
            self.assertEqual((row['reason'],row['quote_count'],row['exit']),('stop',3,98))
        follow(self.db,T+4,paper.quote_rows,60)
        trial = json.loads(self.db.execute("SELECT payload FROM exit_trials").fetchone()[0])
        self.assertEqual({a['exit_sequence'] for a in trial['arms'].values()},{3})
        self.assertEqual(bench.verify(self.db,row)['status'],'incomplete')
        with self.db:
            bench.archive(self.db,T+20,books)
        self.assertEqual([q[4] for q in bench.tape(self.db,row,0)['rows']],[1,2,3])
        self.assertEqual(bench.verify(self.db,row)['status'],'verified')
        self.assertEqual(bench.verify(self.db,dict(row,net=5))['status'],'mismatch')
        with self.db:
            self.db.execute('UPDATE tape_ticks SET ask=ask+.01 WHERE sequence=2')
        self.assertEqual(bench.verify(self.db,row)['status'],'mismatch')
        with self.db:
            self.db.execute('DELETE FROM tape_ticks WHERE sequence=2')
        self.assertEqual(bench.verify(self.db,row)['status'],'incomplete')

    def test_skewed_stop_and_equal_clocks_paginate(self):
        import live_bars
        row = self.waiting()
        self.tick(1,2,2.05,100)
        with self.db:
            paper.advance(self.db,row,T+2,'paper20')
        # Same receipt and exchange clocks, including a tie across worker cycles.
        batch = [(T+2,BTC,T+2.05,100,100.02,i) for i in range(2,1001)]
        live_bars.flush(self.db,batch,T+2)
        with self.db:
            paper.advance(self.db,row,T+2,'paper20')
        self.assertEqual(paper.records(self.db,'1',book='paper20')[0]['sequence'],1000)
        self.tick(1001,2,2.05,98)
        self.tick(1002,2,2.05,103)
        with self.db:
            paper.advance(self.db,row,T+3,'paper20')
            bench.archive(self.db,T+22,('paper20',))
        self.assertEqual((row['reason'],row['quote_count']),('stop',1001))
        first = bench.tape(self.db,row,0)
        self.assertEqual(len(first['rows']),1000)
        second = bench.tape(self.db,row,first['after'])
        self.assertEqual(second['rows'][0][4],1001)
        self.assertIsNone(second['after'])
        self.assertEqual(bench.verify(self.db,row)['status'],'verified')

    def test_guardrails_and_benchmark_mark(self):
        beat = {}
        bench.capture(self.db,T-20,beat,paper.records)
        self.tick(1,6,8.01,95)
        self.tick(2,7,1.95,95)
        self.tick(3,8,10,100)
        self.tick(4,9,10,100.5)
        self.tick(3,10,10,90)
        self.tick(5,11,10,104)
        row = self.waiting()
        with self.db:
            paper.advance(self.db,row,T+11,'paper20')
        bench.capture(self.db,T+20,beat,paper.records,('paper20',))
        self.assertEqual(self.db.execute('SELECT bid FROM marks25').fetchone()[0],100)
        self.assertEqual((row['reason'],row['quote_count'],row['entry_sequence']),('target',3,3))
        self.assertEqual(bench.verify(self.db,row)['status'],'verified')
        result = paper.report(self.db,f'build=20&bar={T}&verify=1',T+21,0)
        self.assertTrue(all(result['checks'].values()))

    def test_fee_floor_and_timeout_replay(self):
        for seq,bid,expected in [(1,101.5,'trail'),(10,100,'timeout')]:
            with self.subTest(expected=expected):
                row = self.waiting()
                self.tick(seq,2,1.9,100)
                self.tick(seq+1,3,2.9,bid)
                self.tick(seq+2,4,3.9,100)
                row['hold'] = 2
                with self.db:
                    paper.advance(self.db,row,T+4,'paper20')
                    bench.archive(self.db,T+22,('paper20',))
                self.assertEqual(row['reason'],expected)
                self.assertEqual(bench.verify(self.db,row)['status'],'verified')
                with self.db:
                    for table in ('fast_ticks','crypto_quotes','tape_ticks','paper20'):
                        self.db.execute('DELETE FROM '+table)

    def test_legacy_position_can_close_without_rewriting_earlier_trades(self):
        row = self.waiting()
        paper.enter(self.db,row,(T+2,T+1.95,100,100.02),T+2,'paper20')
        row.pop('sequence')
        row.pop('entry_sequence')
        with self.db:
            paper.save(self.db,row,'paper20')
            self.db.execute('INSERT INTO fast_quotes VALUES(?,?,?,?,?)',(T+3,BTC,T+2.95,100,100.02))
            self.db.execute('INSERT INTO tape25 VALUES(?,?,?,?,?)',(BTC,T+2,T+1.95,100,100.02))
        paper.init_paper(self.db)
        self.tick(10,4,4.05,98)
        with self.db:
            paper.advance(self.db,row,T+5,'paper20')
            bench.archive(self.db,T+20,('paper20',))
        self.assertEqual((row['reason'],row['quote_count']),('stop',3))
        self.assertEqual(bench.verify(self.db,row)['status'],'legacy')
        self.assertEqual([q[4] for q in bench.tape(self.db,row,0)['rows']],[None,None,10])
        with self.db:
            bench.archive(self.db,T+8*DAY,('paper20',))
        self.assertEqual(bench.tape(self.db,row,0)['rows'],[])

    def test_archive_keeps_sequence_order_at_retention_boundary(self):
        with self.db:
            paper.save(self.db,dict(pair=BTC,bar=T,at=T,state='open',quote_count=1),'paper20')
            # Sparse row IDs simulate a tape at the retention cutoff without 500k inserts.
            self.db.executemany("INSERT INTO tape_ticks VALUES(?,?,?,?,?,?)",
                                [(BTC,T-3,T-3,99,100,1),(BTC,T-2,T-2,99,100,2)])
            self.db.execute("INSERT INTO tape_ticks(rowid,pair,received,exchange,bid,ask,sequence) "
                            "VALUES(500000,?,?,?,?,?,?)",(BTC,T-1,T-1,99,100,3))
            self.db.executemany("INSERT INTO fast_ticks VALUES(?,?,?,?,?,?)",
                                [(T,BTC,T,103,104,5),(T,ETH,T,105,106,7),
                                 (T,BTC,T,100,101,4),(T,BTC,T-6,98,99,6)])
            bench.archive(self.db,T+20,('paper20',))
            bench.archive(self.db,T+21,('paper20',))
        self.assertEqual(self.db.execute("SELECT rowid,sequence FROM tape_ticks ORDER BY rowid").fetchall(),
                         [(500000,3),(500001,4),(500002,5)])
