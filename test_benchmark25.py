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
