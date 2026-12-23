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
                            self.assertEqual(call('/journal',False)[0],401)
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
