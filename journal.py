"""One authoritative journal for every worker. No fallback after cutover."""
import os
import re
import sqlite3
from itertools import chain, islice
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

ERRORS = (sqlite3.Error, psycopg.Error)


@dataclass(frozen=True)
class Postgres:
    path: Path
    dsn: str = field(repr=False)
    schema: str = 'liquidity_v1'

    def open(self, timeout=5, readonly=False):
        if not self.dsn.strip():
            raise ValueError("missing PostgreSQL connection")
        if not re.fullmatch('[a-z][a-z0-9_]{0,48}', self.schema):
            raise ValueError('invalid journal namespace')
        return psycopg.connect(self.dsn, autocommit=True, connect_timeout=5,
            application_name='liquidity-journal',
            options=f'-c search_path={self.schema} -c lock_timeout={int(timeout*1000)} '
                    f'-c default_transaction_read_only={"on" if readonly else "off"} '
                    '-c statement_timeout=15000')


class Session:
    """Adapt only bind markers. Database errors never replay a partial transaction."""
    def __init__(self, target, timeout, readonly):
        self.target, self.timeout, self.readonly = target, timeout, readonly
        self.conn = self.tx = None

    def connection(self):
        if self.tx is None and (self.conn is None or self.conn.closed):
            self.conn = self.target.open(self.timeout, self.readonly)
        return self.conn

    def __enter__(self):
        if self.tx is not None:
            raise RuntimeError('nested journal write')
        tx = self.connection().transaction()
        tx.__enter__()
        self.tx = tx
        return self

    def __exit__(self, *args):
        try:
            return self.tx.__exit__(*args)
        finally:
            self.tx = None

    def close(self):
        if self.conn is not None:
            self.conn.close()

    def execute(self, query, args=()):
        if isinstance(args, dict):
            query = re.sub(r'(?<!:):(\w+)', r'%(\1)s', query)
        else:
            query = query.replace('?', '%s')
        return self.connection().execute(query, args)

    def executemany(self, query, rows):
        # Bound the number of server round trips per tick flush or REST overlap.
        # Only expand simple value tuples, never interpolate data into SQL.
        batch = re.fullmatch(r'(INSERT INTO \w+ VALUES\s*)(\(\?(?:,\?)*\))( ON CONFLICT DO NOTHING)', query)
        if batch:
            prefix, values, suffix = batch.groups()
            items = iter(rows)
            while block := list(islice(items,500)):
                if any(len(row)!=values.count('?') for row in block):
                    raise ValueError('wrong insert width')
                self.execute(prefix+','.join([values]*len(block))+suffix,
                             tuple(chain.from_iterable(block)))
            return
        with self.connection().cursor() as cur:
            cur.executemany(query.replace('?', '%s'), rows)

    def backup(self, dest):
        from migration import export_sqlite
        export_sqlite(self.target, dest)


def connect(target, timeout=5, readonly=False):
    if isinstance(target, Postgres):
        return Session(target, timeout, readonly)
    if readonly:
        return sqlite3.connect(Path(target).resolve().as_uri()+'?mode=ro', uri=True, timeout=timeout)
    return sqlite3.connect(target, timeout=timeout)


def write_lock(db):
    # Railway mounts this journal on just one replica. Each book has one writer.
    if isinstance(db, Session):
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
    else:
        db.execute('BEGIN IMMEDIATE')


def fields(db):
    if isinstance(db, Session):
        return ("json_typeof(payload::json->'regime')", "payload::json->>'seen'",
                "payload::json->>'at'", "payload::json->>'version'")
    return ("json_type(payload,'$.regime')", "payload -> '$.seen'",
            "payload -> '$.at'", "json_extract(payload,'$.version')")


def initialize(db):
    from monitor import init
    from btc_stream import init_crypto
    from paper import init_paper
    init(db)
    init_crypto(db)
    init_paper(db)


def select(path):
    """Only the service entrypoint selects a production backend."""
    from migration import migrate
    mode = os.getenv('LB_JOURNAL', 'sqlite')
    path = Path(path)
    marker = path.with_suffix('.postgres')
    if mode == 'postgres':
        target = Postgres(path, os.environ['LB_DATABASE_URL'])
        migrate(target)
        return target
    if marker.exists() or mode not in ('sqlite', 'validate'):
        raise RuntimeError('journal mode conflicts with cutover state')
    return path


def rehearse(path):
    # A failed rehearsal must not interrupt the existing SQLite collectors.
    from migration import migrate
    from telemetry import emit
    try:
        migrate(Postgres(path, os.environ['LB_DATABASE_URL']), rehearsal=True)
    except Exception as exc:
        emit('lb_migration_failed',level='error',mode='validate',error=type(exc).__name__,
             sqlstate=getattr(exc,'sqlstate',None))
