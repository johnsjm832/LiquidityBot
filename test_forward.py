"""Regression cases for the December 23 journal and shared-account audit."""
import json
import sqlite3
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

import test_adaptive
from core_data import start
from engine import Policy, Signal
from forward import analyze, reserve
from monitor import capture, init


class Shadow(unittest.TestCase):
    def setUp(self):
        self.day = test_adaptive.Routing.day
        self.origin = start(self.day)
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        init(self.db)
        self.make = test_adaptive.Routing().bars
        self.bars = self.make((102,105,101,104),103) + self.make((102,105,101,104),103,65)[30:]

    def ingest(self, bars, symbol='QQQ', expected=None, lag=25):
        n = expected or len(bars)
        with patch('monitor.fetch',return_value=bars):
            capture(self.db,symbol,self.day,n,received=self.origin+60*n+lag)
        return json.loads(self.db.execute('SELECT payload FROM sessions WHERE id=?',
                          (str(self.day)+' '+symbol,)).fetchone()[0])

    def test_receipt_then_first_future_open_and_immediate_stop(self):
        a = self.ingest(self.bars[:30])
        self.assertEqual(a['mode'],'Forward')
        self.assertEqual(a['decision'],self.origin+1800)
        self.assertNotIn('order',self.ingest(self.bars[:31]))
        self.bars[31] = self.bars[31]._replace(opening=D(104),high=D(105),low=D(100))
        b = self.ingest(self.bars[:32])
        self.assertGreater(b['entry_at'],a['received'])
        self.assertEqual((b['levels'][0],b['exit'],b['state']),(104,[31,102],'stop'))
        later = self.ingest(self.bars[:32]+self.bars[33:],expected=65)
        self.assertEqual(later['exit_seen'],b['exit_seen'])
        self.assertEqual(later['exit'],b['exit'])
        self.assertEqual(later['net'],b['net'])

    def test_open_and_first_target(self):
        b = self.bars
        self.ingest(b[:30])
        self.assertEqual(self.ingest(b[:32])['state'],'Open')
        b[32] = b[32]._replace(high=D(109))
        self.assertEqual(self.ingest(b[:33])['state'],'target')

    def test_backfill_and_timeout(self):
        self.bars[60] = self.bars[60]._replace(low=D(102))
        row = self.ingest(self.bars)
        self.assertEqual(row['mode'],'Replay')
        self.assertEqual(row['state'],'timeout')
        self.assertEqual(row['exit'][0],60)
        self.assertEqual(self.ingest(self.bars)['exit'],row['exit'])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM events').fetchone()[0],1)

    def test_turnover_revision_preserves_decision(self):
        b = self.make((98,100,98,99),101,60)
        high = [x._replace(turnover=x.volume*(x.high-D('.1'))) for x in b]
        low = [x._replace(turnover=x.volume*(x.low+D('.1'))) for x in b]
        first = self.ingest(high,'SPY')
        self.assertEqual(first['setup'],'reversion')
        self.assertNotIn('setup',analyze(self.day,'SPY',low,60))
        for _ in range(2):
            revised = self.ingest(low,'SPY')
            self.assertEqual(first['observations'],revised['observations'])
            self.assertEqual(first['checks'],revised['checks'])
            self.assertEqual(revised['revisions'],60)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM bar_log').fetchone()[0],120)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM events WHERE kind='revision'").fetchone()[0],1)
        self.assertEqual(self.ingest(low+self.bars[60:],'SPY')['setup'],'reversion')

    def test_migration_archives_old_snapshot_and_keeps_notes(self):
        key = str(self.day)+' QQQ'
        with self.db:
            self.db.execute("INSERT INTO sessions VALUES (?,?)",(key,'{"old":true}'))
            self.db.execute("INSERT INTO notes VALUES (?,0,'kept')",(key,))
        self.ingest(self.bars)
        self.assertEqual(self.db.execute("SELECT payload FROM events WHERE kind='legacy'").fetchone()[0],
                         '{"old": true}')
        self.assertEqual(self.db.execute('SELECT body FROM notes').fetchone()[0],'kept')

    def test_target_below_cost_and_daily_budget(self):
        self.assertEqual(reserve('BTC',Signal(1,D(28)),D(110936),31,[])[1],'target_below_cost')
        self.assertEqual(reserve('BTC',Signal(1,D(80)),D(110936),31,[])[1],None)
        peer = dict(order=dict(planned='20',notional='1000'),exit=[30,99],pnl='-100')
        self.assertEqual(reserve('QQQ',Signal(1,D(2)),D(100),31,[peer])[1],'limit')

    def test_combined_room_including_same_bar_exit(self):
        peer = dict(order=dict(planned='12',notional='2400'),exit=[31,99])
        signal = Signal(1,D('.5'))
        for i,want in [(31,2),(32,25)]:
            order,reason = reserve('SPY',signal,D(100),i,[peer,peer])
            self.assertIsNone(reason)
            self.assertEqual(order['units'],want)

    def test_shared_replay_march_six(self):
        if not Path('data/iex/2026-03-06.csv').exists():
            self.skipTest('pinned data absent')
        from lab import panel
        day = date(2026,3,6)
        group = dict(panel(Path('data'),'validation'))[day]
        for i in (30,32,45,47):
            rows = [self.ingest_for_march(day,s,group[s][:i]) for s in ('BTC','QQQ','SPY')]
        self.assertEqual(rows[1]['rejected'],'below_minimum')
        total = sum(D(r['order']['notional']) for r in rows if 'order' in r)
        self.assertEqual(round(total,2),D('4517.26'))
        self.assertLessEqual(total,Policy().portfolio*Policy().capital)

    def ingest_for_march(self,day,symbol,bars):
        with patch('monitor.fetch',return_value=bars):
            capture(self.db,symbol,day,len(bars),received=start(day)+60*len(bars)+30)
        return json.loads(self.db.execute('SELECT payload FROM sessions WHERE id=?',
                          (str(day)+' '+symbol,)).fetchone()[0])
