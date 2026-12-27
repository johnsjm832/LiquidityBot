import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from btc_stream import init_crypto, PRODUCTS
import paper
from test_paper import T, BTC
import telemetry
import timing


class Telemetry(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'research.db'
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        init_crypto(self.db)
        paper.init_paper(self.db)
        self.app = SimpleNamespace(db=str(self.path), ops=None, status={}, heartbeat={'at': T},
                                   ws_beats=dict.fromkeys(PRODUCTS, T), paper_beat={'at': T})

    def test_distribution(self):
        self.assertIsNone(timing.distribution([])['p99'])
        self.assertEqual(timing.distribution(range(100,0,-1)),
                         dict(n=100, median=50.5, p95=95, p99=99))

    def test_due_windows(self):
        with self.db:
            for bar, state in [(T-3600, 'data gap'), (T-120, 'missed window'), (T-60, 'data gap')]:
                paper.save(self.db, dict(pair=BTC,bar=bar,state=state,version=timing.VERSION),'paper20')
            for delay in [2, .25]:
                paper.save(self.db, dict(pair=BTC,bar=T,state='no setup',regime='range',
                                         seen=T+delay,version=timing.VERSION),'paper20')
        early = telemetry.decisions(self.db, T+4, 'paper20')
        self.assertEqual((early['samples'],early['data_gaps'],early['absent']), (0,2,177))
        late = telemetry.decisions(self.db, T+5, 'paper20')
        self.assertEqual((late['samples'],late['median_ms'],late['p99_ms']), (1,250,250))
        self.assertEqual((late['missed'],late['data_gaps'],late['absent']), (1,1,177))
        self.assertEqual(telemetry.decisions(self.db,T+5,'paper19')['absent'],16)

    def test_empty_unobserved_gap_and_repaired(self):
        with self.db:
            for i, status in enumerate(['empty','gap','repaired','confirmed'],1):
                self.db.execute('INSERT INTO minute_audit(stamp,product,status) VALUES(?,?,?)',
                                (T-i*60,BTC,status))
                if i>=3:
                    self.db.execute('INSERT INTO crypto_minutes(stamp,product,v) VALUES(?,?,1)',
                                    (T-i*60,BTC))
            self.db.execute('INSERT INTO crypto_minutes(stamp,product,v) VALUES(?,?,1)',(T,BTC))
        a, *rest = telemetry.candles(self.db, T+20)
        self.assertEqual((a['missing'],a['unaudited'],a['gaps'],a['empty'],a['repairs']),
                         (13,11,1,1,1))
        self.assertEqual([f['missing'] for f in rest],[15]*4)

    def test_alert_transitions_and_read_only_sampling(self):
        disk = SimpleNamespace(total=500000,free=1000)
        before = self.path.read_bytes()
        self.app.ws_beats[BTC] = T-100
        self.app.status['Backup'] = 'Failed'
        output = StringIO()
        with redirect_stdout(output), patch('telemetry.shutil.disk_usage',return_value=disk):
            telemetry.poll(self.app,T+20,T-200)
            telemetry.poll(self.app,T+20,T-200)
            self.assertIn('Low snapshot headroom', self.app.ops['alerts'])
            self.assertIn('Volume at least 80% full', self.app.ops['alerts'])
            self.assertIn('Snapshot failed', self.app.ops['alerts'])
            self.app.ws_beats[BTC] = T
            telemetry.poll(self.app,T+20,T-200)
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([e['event'] for e in events if e.get('issue')=='WebSocket heartbeat stale'],
                         ['lb_alert','lb_recovery'])
        self.assertEqual(before, self.path.read_bytes())

    def test_unreadable_db_keeps_alerts_and_does_not_create_file(self):
        self.app.db += '.missing'
        self.app.ops = {'alerts':['Snapshot failed']}
        with redirect_stdout(StringIO()):
            telemetry.poll(self.app,T,T)
        self.assertEqual(self.app.ops['alerts'],['Snapshot failed','Telemetry unavailable'])
        self.assertFalse(Path(self.app.db).exists())

    def test_healthy_and_slow(self):
        with self.db:
            for pair in PRODUCTS:
                for i in range(1,16):
                    self.db.execute("INSERT INTO minute_audit(stamp,product,status) VALUES(?,?,'empty')",
                                    (T-i*60,pair))
            for book,pairs,n in [('paper18',paper.PRODUCTS,4),('paper19',paper.flex.RULES,4),
                                 ('paper20',timing.COMMON,60)]:
                for i in range(n):
                    bar = T-i*(3600//n)
                    for pair in pairs:
                        paper.save(self.db,dict(bar=bar,pair=pair,version=timing.VERSION,state='no setup',
                                                seen=bar+.45,regime='range'),book)
        with patch('telemetry.shutil.disk_usage',return_value=SimpleNamespace(total=10**8,free=10**8)):
            self.assertEqual(telemetry.sample(self.app,T+20,T-100)[0]['alerts'],[])
            with self.db:
                self.db.execute("UPDATE paper18 SET payload=json_set(payload,'$.seen',bar+4.2)")
            health,_ = telemetry.sample(self.app,T+40,T-200)
            self.assertEqual(health['alerts'],['Paper worker stale','paper18 p95 near deadline'])
