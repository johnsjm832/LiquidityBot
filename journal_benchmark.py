"""Synthetic rehearsal. Uses only a temporary journal and a disposable local PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from statistics import median
import os
import sqlite3
import tempfile
import time
from uuid import uuid4

import psycopg
import journal
import migration
import paper
import live_bars
from btc_stream import PRODUCTS
from test_paper import T, BTC, seed


def timed(target):
    def writer(i):
        with closing(journal.connect(target)) as db:
            durations = []
            for k in range(30):
                stamp = T+k
                then = time.perf_counter()
                with db:
                    db.executemany(live_bars.INSERT_TICK,
                                   [(stamp+j/1000,PRODUCTS[i],stamp,100,101,k*100+j) for j in range(100)])
                durations.append((time.perf_counter()-then)*1000)
            return durations

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=5) as pool:
        writes = sorted(x for batch in pool.map(writer,range(5)) for x in batch)
    elapsed = time.perf_counter()-start
    with closing(journal.connect(target)) as db:
        assert db.execute('SELECT count(*) FROM fast_ticks').fetchone()==(15000,)
        paper.step(db,T+1)
        decisions = paper.records(db,'bar=? ORDER BY pair',(T,))
    print(dict(seconds=round(elapsed,3),p50_ms=round(median(writes),3),p95_ms=round(writes[142],3)))
    return [{k:v for k,v in r.items() if k!='lock_ms'} for r in decisions]


def run(directory):
    dsn = os.environ['LB_TEST_PG']
    opts = psycopg.conninfo.conninfo_to_dict(dsn)
    if opts.get('host')!='127.0.0.1' or 'hostaddr' in opts:
        raise ValueError('local test instance required')
    path = directory/'rehearsal.db'
    target = journal.Postgres(path,dsn,'bench_'+uuid4().hex)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('PRAGMA journal_mode=WAL')
        journal.initialize(db)
        seed(db)
        db.executemany('INSERT INTO crypto_quotes VALUES(?,?,?,?,?,?,?,?,?)',
            ((T-5*(i+1),p,i,T-5*(i+1),T-5*(i+1)+0.123,101.0,1,100.98,101.02)
             for i in range(7*86400//5) for p in PRODUCTS))
        db.executemany('INSERT INTO crypto_minutes VALUES(?,?,?,?,?,?,?)',
            ((T-60*(i+1),p,1,2,1,2,1) for i in range(90,90*1440) for p in PRODUCTS))
        db.executemany('INSERT INTO tape_ticks VALUES(?,?,?,?,?,?)',
            ((BTC,T-i*.01,T-i*.01-.001,101.0,101.02,i) for i in range(500000)))
    print('SQLite bytes',path.stat().st_size,flush=True)
    try:
        start = time.perf_counter()
        migration.migrate(target)
        print('Import + parity seconds',round(time.perf_counter()-start,2),flush=True)
        print('SQLite')
        before = timed(path)
        print('PostgreSQL')
        after = timed(target)
        assert before == after and len(before)==len(paper.PRODUCTS)
        print('Decision parity',len(before))
        start = time.perf_counter()
        with closing(sqlite3.connect(directory/'export.db')) as db:
            migration.export_sqlite(target,db)
            assert db.execute('PRAGMA quick_check').fetchone()==('ok',)
        print('Checked reverse export seconds',round(time.perf_counter()-start,2))
    finally:
        with target.open() as pg:
            pg.execute('DROP SCHEMA IF EXISTS '+target.schema+' CASCADE')


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
