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
                                   ws_beats=dict.fromkeys(PRODUCTS, T), paper_beat={'at': T},
                                   archive_beat=dict.fromkeys((*PRODUCTS,'at'),T))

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
            health, _ = telemetry.sample(self.app,T+20,T-100)
            self.assertEqual(health['alerts'],[])
            self.assertEqual(telemetry.startup(health,T-100)['status'],'healthy')
            self.assertIsNone(telemetry.startup(dict(health,warming=True),T-100))
            with self.db:
                self.db.execute("UPDATE paper18 SET payload=json_set(payload,'$.seen',bar+4.2)")
            health,_ = telemetry.sample(self.app,T+40,T-200)
            self.assertEqual(health['alerts'],['Paper worker stale','paper18 p95 near deadline'])
            output = StringIO()
            with redirect_stdout(output):
                telemetry.poll(self.app,T+40,T-200)
            report = next(e for e in map(json.loads,output.getvalue().splitlines())
                          if e['event']=='lb_deployment')
            self.assertEqual((report['level'],report['status'],report['issues']),('warn','degraded',[]))
            self.assertEqual(report['warnings'],health['alerts'])

    def test_archive_stale_and_stalled_position_alerts(self):
        with self.db:
            for pair in PRODUCTS:
                for i in range(1,16):
                    self.db.execute("INSERT INTO minute_audit(stamp,product,status) VALUES(?,?,'empty')",
                                    (T-i*60,pair))
            paper.save(self.db, dict(pair=BTC,bar=T-1800,state='open',at=T-1800,last=T-600,
                                     seen=T-1799,version=timing.VERSION,regime='range',rule='sweep'),'paper18')
        with patch('telemetry.shutil.disk_usage',return_value=SimpleNamespace(total=10**8,free=10**8)):
            # A dead archive worker (stale beat) and an open position with no recent
            # quote are both surfaced once the post-start window has elapsed.
            self.app.archive_beat = {'at': T-400}
            health, _ = telemetry.sample(self.app, T+20, T-400)
        self.assertIn('Archive worker stale', health['alerts'])
        self.assertIn('paper18 '+BTC+' open position without a recent quote', health['alerts'])
        self.assertEqual(health['archive_age_s'], 420)
        self.assertEqual(health['open_positions']['paper18'],1)
        self.assertEqual(health['open_positions']['paper23hour'],0)
        self.assertEqual(sum(health['open_positions'].values()),1)

    def test_deployment_waits_for_post_start_window_and_emits_once(self):
        output = StringIO()
        with redirect_stdout(output), patch.dict('os.environ', RAILWAY_GIT_COMMIT_SHA='a'*40):
            telemetry.poll(self.app,T-40,T-80)
            self.assertIsNone(self.app.ops['startup'])
            telemetry.poll(self.app,T+20,T-80)
            first = self.app.ops['startup']
            telemetry.poll(self.app,T+80,T-80)
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        reports = [e for e in events if e['event']=='lb_deployment']
        self.assertEqual(len(reports),1)
        self.assertEqual((first['commit'],first['status'],first['close']),('a'*12,'degraded',T))
        self.assertEqual(first['decision_missing'],sorted(timing.COMMON))
        self.assertEqual(first['stream_missing'],sorted(PRODUCTS))
        self.assertEqual(self.app.ops['startup'],first)
        self.assertIn('paper20', [e['evidence'].get('book') for e in events if e['event']=='lb_alert'])

    def test_window_distinguishes_empty_repaired_and_missed(self):
        with self.db:
            for pair,status in zip(PRODUCTS,('empty','confirmed','stream','corrected','repaired')):
                self.db.execute('INSERT INTO minute_audit(stamp,product,status) VALUES(?,?,?)',
                                (T-60,pair,status))
            for pair in timing.COMMON:
                r = dict(pair=pair,bar=T,state='data gap',version=timing.VERSION)
                if pair!=BTC:
                    r.update(regime='range',state='no setup')
                paper.save(self.db,r,'paper20')
        w = telemetry.window(self.db,T+20)
        self.assertEqual(w['decision_missing'],[BTC])
        self.assertEqual(w['stream_missing'],[PRODUCTS[-1]])
        self.assertEqual(telemetry.window(self.db,T+14)['close'],T-60)

    def test_alert_evidence_and_read_failure(self):
        self.app.ws_beats[BTC]=T-110
        output = StringIO()
        with redirect_stdout(output):
            telemetry.poll(self.app,T+20,T-200)
            self.app.db += '.missing'
            telemetry.poll(self.app,T+80,T-200)
        alerts = {e['issue']:e['evidence'] for e in map(json.loads,output.getvalue().splitlines())
                  if e['event']=='lb_alert'}
        self.assertEqual(alerts['WebSocket heartbeat stale']['stale_pairs'],[BTC])
        self.assertEqual(alerts['Telemetry unavailable'],{'error':'FileNotFoundError'})
        self.assertEqual(alerts[BTC+' stream gaps']['unaudited'],15)
        self.assertNotIn(self.app.db,output.getvalue())
        self.assertIsNotNone(self.app.ops['startup'])

    def test_archive_liveness_independent_of_refresh_and_trial_freshness(self):
        self.app.archive_beat.update({BTC:T-240,'cleanup_error':'SQLITE_BUSY'})
        with self.db:
            self.db.execute("INSERT INTO exit_trials VALUES(?,?,?,?,?)",
                            ('paper21',T-300,BTC,0,json.dumps(dict(pair=BTC,last=T-190))))
        health,metrics = telemetry.sample(self.app,T,T-300)
        self.assertNotIn('Archive worker stale',health['alerts'])
        self.assertIn('Archive cleanup failed',health['alerts'])
        self.assertIn(BTC+' archive refresh stale',health['alerts'])
        self.assertEqual(health['ws_age_s'],0)
        self.assertEqual(next(f['rest_age_s'] for f in metrics if f.get('pair')==BTC),240)
        issue = 'Build 24 '+BTC+' unfinished trial without a recent quote'
        self.assertIn(issue,health['alerts'])
        self.assertEqual(telemetry.evidence(issue,health,metrics),dict(last_quote_age_s=190))

    def test_projected_decisions_preserve_pair_version_and_delay_precision(self):
        seen = T+.1234567
        with self.db:
            for pair,version in [(BTC,timing.VERSION),('TAO-USD',timing.VERSION),('ETH-USD','old')]:
                paper.save(self.db,dict(pair=pair,bar=T,state='no setup',regime='range',
                                        seen=seen,version=version),'paper20')
            for bar,fields in [(T-60,{}),(T-120,dict(seen=T-114.3245))]:
                paper.save(self.db,dict(pair=BTC,bar=bar,state='missed window',
                                        version=timing.VERSION,**fields),'paper20')
        metric = telemetry.decisions(self.db,T+5,'paper20')
        self.assertEqual((metric['samples'],metric['absent'],metric['missed']),(1,177,2))
        self.assertEqual(metric['median_ms'],round((seen-T)*1000,3))
        self.assertEqual(metric['max_missed_delay_s'],round((T-114.3245)-(T-120),3))

    def test_integer_latency_keeps_wire_type(self):
        with self.db:
            paper.save(self.db,dict(bar=T,pair=BTC,seen=T+1,version=timing.VERSION,
                                    state='no setup',regime='range'),'paper20')
        metric = telemetry.decisions(self.db,T+5,'paper20')
        self.assertIs(type(metric['p95_ms']),int)
        self.assertEqual(metric['p95_ms'],1000)
