"""Replay the portable paper fixtures on an isolated local PostgreSQL server."""
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import psycopg

import journal
import migration
import test_benchmark25
import test_challengers
import test_flex
import test_paper
import test_timing


class FixtureSession(journal.Session):
    def commit(self):
        self.connection().commit()

    def rollback(self):
        self.connection().rollback()


class PostgresFixture:
    def setUp(self):
        super().setUp()
        dsn = os.environ['LB_TEST_PG']
        opts = psycopg.conninfo.conninfo_to_dict(dsn)
        if opts.get('host')!='127.0.0.1' or 'hostaddr' in opts:
            self.fail('disposable loopback PostgreSQL required')
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name)/'fixture.db'
        with closing(sqlite3.connect(path)) as source, source:
            self.db.backup(source)
            journal.initialize(source)
            # Some fixtures intentionally begin with an empty market.
            source.execute("INSERT INTO crypto_minutes VALUES (1,'fixture',1,1,1,1,1)")
        target = journal.Postgres(path,dsn,'fixture_'+uuid4().hex)
        def cleanup():
            with target.open() as pg:
                pg.execute('DROP SCHEMA IF EXISTS '+target.schema+' CASCADE')
        self.addCleanup(cleanup)
        migration.migrate(target)
        self.db = FixtureSession(target,5,False)
        self.addCleanup(self.db.close)
        self.db.execute("DELETE FROM crypto_minutes WHERE product='fixture'")


class Forward(PostgresFixture,test_challengers.Forward):
    pass


class Adaptive(PostgresFixture,test_flex.Adaptive):
    pass


class Paper(PostgresFixture,test_paper.Paper):
    pass


class Timing(PostgresFixture,test_timing.Timing):
    # SQLite row_factory and total_changes instrumentation.
    test_read_only_six_bars_of_longest_due_clock = None
    test_rest_first_then_revision_and_reversion = None


class Benchmarks(PostgresFixture,test_benchmark25.Benchmarks):
    # Explicit sparse SQLite rowids are different from PostgreSQL identities.
    test_archive_keeps_sequence_order_at_retention_boundary = None


if __name__=='__main__':
    unittest.main()
