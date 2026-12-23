import unittest
from http.client import HTTPConnection
from threading import Thread

from service import server


class SnapshotTest(unittest.TestCase):
    def test_routes(self):
        with server(0) as app:
            thread = Thread(target=app.serve_forever)
            thread.start()
            try:
                for method, path, code, expected in [
                    ('GET','/healthz',200,b'"status":"ok"'),
                    ('GET','/',200,b'-10.81R'), ('HEAD','/',200,b''),
                    ('GET','/service.py',404,b'404'), ('POST','/',501,b'501')]:
                    conn = HTTPConnection('127.0.0.1', app.server_port,timeout=3)
                    try:
                        conn.request(method,path)
                        response = conn.getresponse()
                        self.assertEqual(response.status,code)
                        self.assertIn(expected,response.read())
                    finally:
                        conn.close()
            finally:
                app.shutdown()
                thread.join()
