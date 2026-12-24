import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from unittest.mock import patch, MagicMock

from btc_stream import Ticker, stream, SUBSCRIBE

MSG = dict(type='ticker',product_id='BTC-USD',sequence=5,
           time='2026-12-23T15:00:00Z',price='90000',last_size='0.02',
           best_bid='89999.99',best_ask='90000.01')
NOW = datetime.fromisoformat(MSG['time']).timestamp()


class StreamTests(unittest.TestCase):
    def test_stale_and_out_of_order(self):
        t = Ticker()
        self.assertEqual(t.accept(MSG,NOW)['spread'],0.02)
        self.assertIsNone(t.accept(MSG,NOW))
        self.assertIsNone(t.accept(dict(MSG,sequence=4),NOW))
        self.assertIsNone(t.snapshot(NOW+16)['tick'])
        t.disconnect()
        self.assertFalse(t.snapshot(NOW)['live'])

    def test_bad_quotes(self):
        t = Ticker()
        for changes in [dict(type='heartbeat'),dict(product_id='ETH-USD'),dict(price='nan'),
                        dict(best_bid='90001'),dict(last_size='0'),dict(time='bad')]:
            self.assertIsNone(t.accept(dict(MSG,**changes),NOW))
        self.assertIsNone(t.accept(MSG,NOW+30))
        with self.assertRaises(ConnectionError):
            t.accept(dict(type='error'),NOW)

    def test_resubscribe_and_sample(self):
        t = Ticker()
        with tempfile.TemporaryDirectory() as folder, patch('websockets.sync.client.connect') as connect, \
                patch('btc_stream.time.time',return_value=NOW), \
                patch('btc_stream.time.sleep',side_effect=[None,KeyboardInterrupt]):
            ws = MagicMock()
            connect.return_value.__enter__.return_value=ws
            ws.recv.side_effect=[TimeoutError(),json.dumps(MSG),json.dumps(dict(MSG,sequence=6)),TimeoutError()]
            path=folder+'/journal.db'
            with self.assertRaises(KeyboardInterrupt):
                stream(path,t)
            self.assertEqual(ws.send.call_count,2)
            ws.send.assert_called_with(SUBSCRIBE)
            self.assertEqual(t.count,2)
            self.assertFalse(t.snapshot(NOW)['live'])
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT sequence FROM btc_samples').fetchall(),[(5,)])
