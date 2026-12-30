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
            beats = {}
            heartbeat = dict(MSG, type='heartbeat', last_trade_id=1)
            ws.recv.side_effect=[TimeoutError(),json.dumps(heartbeat),json.dumps(MSG),
                                 json.dumps(dict(MSG,sequence=6)),TimeoutError()]
            path=folder+'/journal.db'
            with self.assertRaises(KeyboardInterrupt):
                stream(path,{"BTC-USD":t},beats)
            self.assertEqual(beats,{"BTC-USD":NOW})
            self.assertEqual(ws.send.call_count,2)
            ws.send.assert_called_with(SUBSCRIBE)
            self.assertEqual(t.count,2)
            self.assertFalse(t.snapshot(NOW)['live'])
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT sequence FROM crypto_quotes').fetchall(),[(5,)])
                self.assertEqual(db.execute('SELECT sequence FROM fast_ticks ORDER BY sequence').fetchall(),
                                 [(5,),(6,)])

    def test_products_isolated_across_midnight(self):
        from btc_stream import PRODUCTS, record, init_crypto
        self.assertEqual(json.loads(SUBSCRIBE)['product_ids'],list(PRODUCTS))
        with closing(sqlite3.connect(':memory:')) as db:
            init_crypto(db)
            for product in PRODUCTS:
                t = Ticker(product)
                msg = dict(MSG, product_id=product, time='2026-12-24T00:00:00Z')
                now = datetime.fromisoformat(msg['time']).timestamp()
                tick = t.accept(msg,now)
                record(db,product,tick)
                record(db,product,tick)
                self.assertTrue(t.snapshot(now)['live'])
            self.assertEqual(db.execute('SELECT count(*) FROM crypto_quotes').fetchone()[0],5)

    def test_candles_are_bounded_and_missing_minutes_stay_missing(self):
        from btc_stream import init_crypto
        from crypto_history import backfill, coverage, ingest
        end = int(NOW)
        data = [[end+i*60,100,103,101,102,10] for i in (-5,-3,-1,0)]
        with closing(sqlite3.connect(':memory:')) as db, patch('crypto_history.fetch',return_value=data):
            init_crypto(db)
            for _ in range(2):
                self.assertEqual(ingest(db,'SOL-USD',end-240,end),2)
            self.assertEqual(coverage(db,end+60)['SOL-USD']['minutes'],2)
            with self.assertRaises(ValueError):
                ingest(db,'SOL-USD',end-301*60,end)
            backfill(db,'ETH-USD',end)
            self.assertEqual(db.execute('SELECT before FROM backfill').fetchone()[0],end-240*60)

    def test_archive_recovers_from_locked_cleanup_without_false_refresh(self):
        import crypto_history as history
        from btc_stream import init_crypto
        with tempfile.TemporaryDirectory() as folder, closing(sqlite3.connect(folder+'/journal')) as writer, \
                closing(sqlite3.connect(folder+'/journal',timeout=0)) as worker:
            init_crypto(writer)
            with writer:
                writer.execute("INSERT INTO crypto_minutes(stamp,product) VALUES(1,'old')")
            writer.execute("BEGIN IMMEDIATE")
            beat = {}
            cycles = []
            def pause(seconds):
                if seconds>1:
                    cycles.append(beat.copy())
                    writer.rollback()
                    if len(cycles)==2:
                        raise KeyboardInterrupt
            with patch('crypto_history.sqlite3.connect',return_value=worker), \
                    patch('crypto_history.PRODUCTS',(MSG['product_id'],)), \
                    patch('crypto_history.fetch',side_effect=[TimeoutError(),[[NOW-120,98,101,99,100,1]]]), \
                    patch('crypto_history.backfill'),patch('crypto_history.time.time',return_value=NOW+3), \
                    patch('crypto_history.time.sleep',side_effect=pause):
                with self.assertRaises(KeyboardInterrupt):
                    history.archive(folder+'/journal',beat)
            self.assertEqual(cycles[0],dict(at=NOW+3,cleanup_error='SQLITE_BUSY'))
            self.assertEqual(cycles[1],{'at':NOW+3,MSG['product_id']:NOW+3})
            self.assertEqual(writer.execute('SELECT stamp FROM crypto_minutes').fetchall(),[(NOW-120,)])

    def test_sample_and_pending_ticks_share_one_commit(self):
        from btc_stream import init_crypto, record
        with closing(sqlite3.connect(':memory:')) as db:
            init_crypto(db)
            tick = Ticker().accept(MSG,NOW)
            pending = [(NOW-.5,'ETH-USD',NOW-.6,30,31,4)]
            db.execute("""CREATE TRIGGER reject BEFORE INSERT ON crypto_quotes
                          BEGIN SELECT RAISE(ABORT,'sample rejected'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                record(db,'BTC-USD',tick,pending)
            self.assertEqual(len(pending),1)
            self.assertEqual(db.execute('SELECT count(*) FROM fast_ticks').fetchone(),(0,))
            db.execute('DROP TRIGGER reject')
            trace = []
            db.set_trace_callback(trace.append)
            record(db,'BTC-USD',tick,pending)
            self.assertFalse(pending)
            self.assertEqual(trace.count('COMMIT'),1)
            self.assertEqual(db.execute('SELECT sequence FROM fast_ticks ORDER BY received').fetchall(),
                             [(4,),(5,)])
            self.assertEqual(db.execute('SELECT sequence FROM crypto_quotes').fetchall(),[(5,)])
