"""Offline fixtures and optional integration tests on a disposable local PostgreSQL."""
import multiprocessing
import os
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
import archive_worker
import crypto_history
import journal
import live_bars
import migration
import monitor
import paper
import telemetry
import validation_feed
from test_paper import T, BTC, seed, quote


def quiet_archive(path, sender):
    with patch('crypto_history.fetch',return_value=[]), patch('crypto_history.PRODUCTS',(BTC,)), \
            patch('crypto_history.time.time',return_value=T+3), patch('crypto_history.backfill'), \
            patch('crypto_history.time.sleep',side_effect=[None,None,None,KeyboardInterrupt()]):
        try:
            crypto_history.archive(path,archive_worker.Progress(sender))
        except KeyboardInterrupt:
            pass


class Journal(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'research.db'
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        journal.initialize(self.db)

    def test_reject_unverified_empty(self):
        with patch('crypto_history.fetch',return_value=[]):
            for status in ('gap','empty'):
                with self.db:
                    self.db.execute('INSERT INTO minute_audit(stamp,product,status) VALUES(?,?,?)',
                                    (T-60,BTC,status))
                if status=='gap':
                    with self.assertRaises(ValueError):
                        crypto_history.ingest(self.db,BTC,T-60,T)
                    self.db.execute('DELETE FROM minute_audit')
            self.assertEqual(crypto_history.ingest(self.db,BTC,T-60,T),0)
            with self.assertRaises(ValueError):
                crypto_history.ingest(self.db,BTC,T-120,T)
            self.assertEqual(self.db.execute('SELECT count(*) FROM crypto_minutes').fetchone()[0],0)

    def test_archive_child_reports_verified_quiet_window(self):
        with self.db:
            self.db.executemany("INSERT INTO minute_audit(stamp,product,status) VALUES(?,?,'empty')",
                                [(T-offset,BTC) for offset in (60,120,180)])
        ctx = multiprocessing.get_context('spawn')
        reader, writer = ctx.Pipe(duplex=False)
        with reader, writer:
            child = ctx.Process(target=quiet_archive,args=(self.path,writer))
            child.start()
            writer.close()
            child.join(15)
            if child.is_alive():
                child.kill()
                child.join()
            self.assertEqual(child.exitcode,0)
            self.assertEqual(reader.recv(),{BTC:T+3})
            self.assertEqual(reader.recv(),{BTC:T+3,'at':T+3})
        self.assertFalse(self.db.execute('SELECT 1 FROM crypto_minutes').fetchone())

    def test_repair_preserves_evidence_and_decision(self):
        row = [T-60,98,103,99,102,1]
        with self.db:
            self.db.execute("INSERT INTO minute_audit(stamp,product,status,original) VALUES(?,?,'gap','null')",
                            (T-60,BTC))
            paper.save(self.db,dict(pair=BTC,bar=T,state='data gap'))
        with patch('crypto_history.fetch',return_value=[row,row]):
            with self.assertRaises(ValueError):
                crypto_history.ingest(self.db,BTC,T-60,T)
        with patch('crypto_history.fetch',return_value=[row]):
            for _ in range(2):
                crypto_history.ingest(self.db,BTC,T-60,T)
        self.assertEqual(self.db.execute('SELECT status,original FROM minute_audit').fetchone(),('repaired','null'))
        self.assertEqual(self.db.execute('SELECT count(*) FROM rest_observations').fetchone(),(1,))
        self.assertEqual(self.db.execute('SELECT state FROM paper18').fetchone(),('data gap',))

    def test_shadow_pair_discovery_uses_default_spot_endpoint(self):
        with patch('validation_feed.urlopen') as request:
            response = request.return_value.__enter__.return_value
            response.read.return_value = (
                b'{"error":[],"result":{"XXBTZUSD":{"status":"online","wsname":"XBT/USD"}}}')
            self.assertEqual(validation_feed.pairs(),{BTC:'XXBTZUSD'})
            self.assertEqual(request.call_args.args[0].full_url,
                             'https://api.kraken.com/0/public/AssetPairs')

    def test_shadow_isolation(self):
        spot = {'XXBTZUSD':dict(status='online',wsname='XBT/USD'),
                'TAOEUR':dict(status='online',wsname='TAO/EUR'),
                'TAOUSD':dict(status='offline',wsname='TAO/USD')}
        with patch('validation_feed.public',return_value=spot):
            self.assertEqual(validation_feed.pairs(),{BTC:'XXBTZUSD'})
        row = [T-120,'100','102','99','101','100','1',2]
        with patch('validation_feed.public',return_value={'XXBTZUSD':[row,[T-60,*row[1:]]]}):
            for _ in range(2):
                stats = validation_feed.compare(self.db,BTC,'XXBTZUSD',T+60)
                self.assertEqual(stats['matched'],0)
            self.assertFalse(self.db.execute('SELECT 1 FROM crypto_minutes').fetchone())
            self.assertEqual(self.db.execute('SELECT stamp FROM kraken_shadow').fetchall(),[(T-120,)])
            self.db.execute('INSERT INTO crypto_minutes VALUES (?,?,?,?,?,?,?)',(T-120,BTC,100,100,100,100,1))
            self.assertEqual(validation_feed.compare(self.db,BTC,'XXBTZUSD',T+60)['max_close_diff_bp'],100)
            self.assertEqual(self.db.execute('SELECT c FROM crypto_minutes').fetchone(),(100,))

    def test_stale_fallback_fenced(self):
        self.path.with_suffix('.postgres').write_text('fenced')
        with patch.dict(os.environ,LB_JOURNAL='sqlite'):
            with self.assertRaises(RuntimeError):
                journal.select(self.path)

    def pg_target(self):
        url = os.getenv('LB_TEST_PG')
        if not url:
            self.skipTest('set LB_TEST_PG for disposable local PostgreSQL')
        opts = psycopg.conninfo.conninfo_to_dict(url)
        if opts.get('host')!='127.0.0.1' or 'hostaddr' in opts:
            self.fail('use an isolated local test database')
        target = journal.Postgres(self.path,url,'test_'+uuid4().hex)
        def cleanup():
            with target.open() as pg:
                pg.execute('DROP SCHEMA IF EXISTS '+target.schema+' CASCADE')
        self.addCleanup(cleanup)
        return target

    def test_reject_unknown_table_without_printing_private_names(self):
        self.db.execute('CREATE TABLE private_example (x TEXT)')
        with patch('telemetry.emit') as emit, self.assertRaises(ValueError):
            migration.transfer(self.db, None)
        emit.assert_called_once_with('lb_import_check',level='error',check='tables',
                                     missing=[],unexpected_count=1)

    def test_mismatch_never_logs_original_values_or_promotes(self):
        target = self.pg_target()
        seed(self.db)
        with self.db:
            self.db.execute("INSERT INTO notes VALUES ('n',1,'private body')")
        actual = migration.read_pg
        def changed(pg, name, query):
            for row in actual(pg,name,query):
                yield (row[0],row[1],'different body',row[3]) if name=='notes' else row
        with patch('migration.read_pg',changed), patch('telemetry.emit') as emit:
            with self.assertRaises(ValueError):
                migration.migrate(target)
        emit.assert_called_once_with('lb_import_check',level='error',check='content',
                                     table='notes',column='body',offset=0,
                                     sqlite_type='str',postgres_type='str')
        self.assertFalse(self.path.with_suffix('.postgres').exists())
        with target.open() as pg:
            self.assertIsNone(pg.execute("SELECT to_regclass('notes')").fetchone()[0])

    def test_original_btc_samples_survive_rehearsal_import_and_export(self):
        target = self.pg_target()
        seed(self.db)
        tick = (T,9007199254740993,T-.25,T+.1,34567.125,.000001,34567.1,34567.15)
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS btc_samples (
                second INTEGER PRIMARY KEY, sequence INTEGER, exchange REAL,
                received REAL, price REAL, size REAL, bid REAL, ask REAL)""")
            self.db.execute('INSERT INTO btc_samples VALUES (?,?,?,?,?,?,?,?)',tick)
        migration.migrate(target,rehearsal=True)
        self.assertFalse(self.path.with_suffix('.postgres').exists())
        migration.migrate(target)
        with target.open(readonly=True) as pg:
            self.assertEqual(pg.execute('SELECT * FROM btc_samples').fetchall(),[tick])
            receipt = pg.execute('SELECT manifest FROM migration_receipt').fetchone()[0]
            self.assertEqual(receipt['btc_samples'],list(migration.digest([tick])))
        with closing(sqlite3.connect(':memory:')) as copy:
            migration.export_sqlite(target,copy)
            self.assertEqual(copy.execute('SELECT * FROM btc_samples').fetchall(),[tick])
            self.assertEqual(copy.execute('PRAGMA integrity_check').fetchall(),[('ok',)])

    def test_atomic_migration_and_recovery(self):
        target = self.pg_target()
        seed(self.db)
        with self.db:
            self.db.execute("INSERT INTO notes VALUES ('n',1,'line 1'||char(10)||'é')")
            self.db.executemany('INSERT INTO sessions VALUES (?,?)',
                                [(k,'{}') for k in ('A-b','a','A','a_B','z','é')])
            self.db.execute("INSERT INTO events VALUES (96,'n',1,'k','{}')")
            self.db.execute("INSERT INTO tape_ticks VALUES ('p',1.000000000000001,1,3,4,9007199254740993)")
            self.db.execute("DROP TABLE kraken_shadow")
            self.db.execute("DROP TABLE rest_observations")
        migration.migrate(target,rehearsal=True)
        with target.open() as pg:
            self.assertIsNone(pg.execute("SELECT to_regclass('crypto_minutes')").fetchone()[0])
        with patch('migration.read_pg',return_value=iter(())):
            with self.assertRaises(ValueError):
                migration.migrate(target)
        self.assertFalse(self.path.with_suffix('.postgres').exists())
        migration.migrate(target)
        with closing(journal.connect(target)) as db:
            with db:
                monitor.event(db,'n',2,'next',{})
            self.assertEqual(db.execute('SELECT max(seq) FROM events').fetchone(),(97,))
            with self.assertRaises(ValueError), db:
                db.execute('DELETE FROM notes')
                raise ValueError('injected')
            migration.migrate(target)
            with closing(sqlite3.connect(':memory:')) as copy:
                db.backup(copy)
                self.assertIsNone(copy.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='btc_samples'").fetchone())
                self.assertEqual(copy.execute('SELECT body FROM notes').fetchone(),('line 1\né',))
                self.assertEqual(copy.execute('SELECT max(seq) FROM events').fetchone(),(97,))
                self.assertEqual(copy.execute('SELECT sequence FROM tape_ticks').fetchone(),(9007199254740993,))
        self.path.with_suffix('.postgres').write_text('wrong-volume')
        with self.assertRaises(RuntimeError):
            migration.migrate(target)

    def test_postgres_parity(self):
        target = self.pg_target()
        seed(self.db)
        migration.migrate(target)
        def exercise(db):
            paper.step(db,T+1)
            quote(db,BTC,T+2)
            paper.step(db,T+3)
            quote(db,BTC,T+4,110)
            paper.step(db,T+5)
            paper.research_cycle(db,{},T+6)
            with patch('crypto_history.fetch',return_value=[[T,100,102,100,102,1]]):
                crypto_history.ingest(db,BTC,T,T+60)
            return (telemetry.decisions(db,T+10,'paper18'),list(telemetry.candles(db,T+10)),
                    paper.report(db,'',T+12,T))
        with closing(journal.connect(target)) as db:
            self.assertEqual(exercise(self.db),exercise(db))
        with closing(journal.connect(target,readonly=True)) as reader:
            with self.assertRaises(psycopg.errors.ReadOnlySqlTransaction):
                reader.execute('DELETE FROM paper18')

    def test_dashboard_and_snapshot_use_promoted_data(self):
        from http.client import HTTPConnection
        from threading import Thread
        from service import server
        target = self.pg_target()
        seed(self.db)
        migration.migrate(target)
        with closing(journal.connect(target)) as db, db:
            db.execute("INSERT INTO sessions VALUES ('test','{}')")
        self.assertFalse(self.db.execute("SELECT 1 FROM sessions").fetchone())
        with server(0,target,'fixture-local-only') as app:
            thread = Thread(target=app.serve_forever)
            thread.start()
            try:
                now = time.time()
                health, _ = telemetry.sample(app,now,now)
                self.assertEqual(health['backend'],'postgres')
                for route in ('/note','/journal','/paper?build=20','/paper?build=23hour'):
                    with closing(HTTPConnection('127.0.0.1',app.server_port,timeout=5)) as conn:
                        headers = {'Authorization':app.auth.decode(),'X-Journal':'1'}
                        if route=='/note':
                            conn.request('POST',route,'{"key":"test","body":"verified"}',headers)
                        else:
                            conn.request('GET',route,headers=headers)
                        response = conn.getresponse()
                        data = response.read()
                        self.assertEqual(response.status,201 if route=='/note' else 200)
                        if route=='/journal':
                            self.assertIn(b'verified',data)
            finally:
                app.shutdown()
                thread.join()
        with closing(journal.connect(target)) as db:
            path = monitor.snapshot(db,self.path.parent/'postgres-recovery','2026-12-30')
        with closing(sqlite3.connect(path)) as copy:
            self.assertEqual(copy.execute('SELECT body FROM notes').fetchone(),('verified',))

    def test_concurrent_ingestion_and_rollback(self):
        target = self.pg_target()
        seed(self.db)
        migration.migrate(target)
        def write(i):
            with closing(journal.connect(target)) as db:
                for offset in range(5):
                    with db:
                        db.executemany(live_bars.INSERT_TICK,
                            [(T+j/1000,BTC,T,99,100,j) for j in range(offset*100,(offset+1)*100)])
                    if i==0:
                        paper.step(db,T+1)
        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(write,range(4)))
        with closing(journal.connect(target)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM fast_ticks').fetchone(),(500,))
            self.assertEqual(len(paper.records(db,'bar=?',(T,))),len(paper.PRODUCTS))
        print('Concurrent replay seconds',round(time.monotonic()-started,3))
