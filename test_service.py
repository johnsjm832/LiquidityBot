import unittest
import tempfile
import json
import sqlite3
from datetime import date
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import patch
from service import server
from monitor import capture, analyze
import test_adaptive as fixtures


class JournalTest(unittest.TestCase):
    def test_gap(self):
        bars = fixtures.Routing().bars((98,99,95,96),97)
        with self.assertRaises(ValueError):
            analyze(fixtures.Routing.day,'QQQ',bars[1:],30)
        self.assertEqual(analyze(fixtures.Routing.day,'QQQ',bars,30)['state'],'Short disabled')

    def test_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder+'/journal'
            for turn in range(2):
                with server(0,path,'test-password-1234') as app:
                    thread = Thread(target=app.serve_forever)
                    thread.start()
                    def call(route,auth=True,body=None,token=True):
                        conn = HTTPConnection('127.0.0.1',app.server_port,timeout=3)
                        headers = {'Authorization':app.auth.decode()} if auth else {}
                        if token:
                            headers['X-Journal']='1'
                        conn.request('POST' if body else 'GET',route,body,headers)
                        res = conn.getresponse()
                        value = res.status,res.read()
                        conn.close()
                        return value
                    try:
                        if turn==0:
                            db = sqlite3.connect(path)
                            with patch('monitor.fetch',return_value=fixtures.Routing().bars((102,105,101,104),103)):
                                capture(db,'BTC',fixtures.Routing.day,30)
                            db.close()
                            self.assertEqual(call('/healthz',False)[0],200)
                            self.assertEqual(call('/',False)[0],401)
                            app.ops = {'at': 123, 'alerts': ['Collector stale']}
                            self.assertEqual(call('/journal',False)[0],401)
                            self.assertEqual(json.loads(call('/journal')[1])['ops'],app.ops)
                            self.assertNotIn(b'Collector stale',call('/healthz',False)[1])
                            self.assertIn(b'Median / p95 / p99',call('/')[1])
                            self.assertEqual(call('/paper',False)[0],401)
                            self.assertEqual(call('/paper?pair=QQQ')[0],400)
                            self.assertEqual(call('/paper?build=20',False)[0],401)
                            sample=json.loads(call('/paper?build=20')[1])
                            self.assertEqual(sample['pairs'],['BTC-USD','ETH-USD','SOL-USD'])
                            self.assertEqual(sample['timing']['decision']['n'],0)
                            for build in ('21','22','23','23raw','23hour'):
                                url = '/paper?build='+build
                                self.assertEqual(call(url,False)[0],401)
                                self.assertEqual(call(url+'&pair=TAO-USD')[0],400)
                                result = json.loads(call(url)[1])
                                self.assertEqual(result['build'],'paper'+build)
                                self.assertEqual(len(result['trials']),6)
                                self.assertIsNone(result['score'])
                            self.assertEqual(call('/paper?build=19',False)[0],401)
                            self.assertEqual(call('/paper?build=19&pair=ZEC-USD')[0],400)
                            current=json.loads(call('/paper?build=19&pair=TAO-USD')[1])
                            self.assertEqual(current['build'],'paper19')
                            self.assertEqual(current['pairs'],['BTC-USD','ETH-USD','SOL-USD','TAO-USD'])
                            self.assertIn(b'psBuild',call('/')[1])
                            self.assertEqual(call('/paper',body='{}')[0],403)
                            snap = json.loads(call('/paper?pair=SOL-USD')[1])
                            self.assertEqual(snap['pair'],'SOL-USD')
                            self.assertEqual(len(snap['pairs']),4)
                            self.assertEqual(call('/markets',False)[0],401)
                            self.assertEqual(len(json.loads(call('/markets')[1])),5)
                            self.assertEqual(call('/btc',False)[0],401)
                            self.assertFalse(json.loads(call('/btc')[1])['live'])
                            self.assertEqual(call('/readyz',False)[0],401)
                            app.status['BTC']='Collection failed'
                            self.assertEqual(call('/readyz')[0],503)
                            self.assertEqual(call('/healthz')[0],200)
                            app.heartbeat['at']=0
                            self.assertEqual(call('/healthz')[0],503)
                            self.assertEqual(call('/service.py')[0],404)
                            self.assertIn(b'-10.81R',call('/')[1])
                            body = json.dumps(dict(key=str(fixtures.Routing.day)+' BTC',body='saved observation'))
                            self.assertEqual(call('/note',True,body,False)[0],403)
                            self.assertEqual(call('/note',True,body)[0],201)
                        self.assertIn(b'saved observation',call('/journal')[1])
                    finally:
                        app.shutdown()
                        thread.join()

    def test_missing_vs_excluded_and_recovery(self):
        from monitor import init
        bars = fixtures.Routing().bars((98,100,98,99),101,60)
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        init(db)
        def run(data):
            with patch('monitor.fetch',return_value=data):
                return capture(db,'QQQ',fixtures.Routing.day,60)
        self.assertIn('no evaluation',run(bars[1:]))
        self.assertIn('Incomplete evaluation',run(bars[:34]+bars[35:47]+bars[48:]))
        row = json.loads(db.execute('SELECT payload FROM sessions').fetchone()[0])
        self.assertEqual((row['absent'],row['excluded'],row['missing']),(2,24,26))
        self.assertEqual(len(row['checks']),1)
        self.assertIn('60/60 usable',run(bars))
        with self.assertRaises(ValueError):
            run(bars[:15]+bars[14:])
        with self.assertRaises(ValueError):
            run(bars[:10]+bars[11:])

    def test_recovery_and_rotation(self):
        from monitor import init, snapshot
        from contextlib import closing
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder, closing(sqlite3.connect(':memory:')) as db:
            init(db)
            with db:
                db.execute("INSERT INTO notes VALUES ('id',1,'saved')")
            for i in (1,2,3):
                target = snapshot(db,folder,date(2026,1,i))
            self.assertEqual(len(list(Path(folder).glob('journal-*.sqlite'))),2)
            with closing(sqlite3.connect(target)) as saved, closing(sqlite3.connect(':memory:')) as recovered:
                saved.backup(recovered)
                self.assertEqual(recovered.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                self.assertEqual(recovered.execute('SELECT body FROM notes').fetchone()[0],'saved')

    def test_readiness(self):
        from datetime import datetime
        from monitor import readiness, NY, SYMBOLS
        now = datetime(2026,1,5,12,10,tzinfo=NY)
        rows = {'2026-01-05 '+s:dict(candles=[1]*150) for s in SYMBOLS}
        beat = now.timestamp()
        self.assertTrue(readiness({},rows,beat,now)['ready'])
        self.assertFalse(readiness({},rows,beat-181,now)['ready'])
        self.assertTrue(readiness({'QQQ':'Missing APCA_PAPER_KEY'},rows,beat,now)['ready'])
        rows['2026-01-05 BTC']['candles'].pop()
        self.assertFalse(readiness({},rows,beat,now)['ready'])

    def test_busy_reader_quote_writer_and_recovery_copy(self):
        from contextlib import closing
        from monitor import snapshot
        from test_paper import quote, T, BTC
        with tempfile.TemporaryDirectory() as folder:
            path = folder+'/journal'
            with server(0,path,'test-password-1234'), closing(sqlite3.connect(path)) as reader, \
                    closing(sqlite3.connect(path,timeout=.05)) as writer:
                self.assertEqual(reader.execute('PRAGMA journal_mode').fetchone(),('wal',))
                reader.execute('BEGIN')
                self.assertEqual(reader.execute('SELECT count(*) FROM fast_ticks').fetchone(),(0,))
                quote(writer,BTC,T)
                self.assertEqual(reader.execute('SELECT count(*) FROM fast_ticks').fetchone(),(0,))
                saved = snapshot(writer,folder,'2026-12-29')
                with closing(sqlite3.connect(saved)) as copy:
                    self.assertEqual(copy.execute('SELECT sequence FROM fast_ticks').fetchone(),(T,))
                    self.assertEqual(copy.execute('PRAGMA integrity_check').fetchone(),('ok',))
