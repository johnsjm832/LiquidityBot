# Railway journal rollout · Builds 26–31

All changes are for paper research. This is a runbook for a staged rollout. Check the running commit and latest health sample to determine what is live.

## Ownership and recovery

The single Railway application owns the journal. All production readers and writers receive one database target, including the dashboard, paper books, archive process, telemetry and recovery job. Coinbase Exchange remains authoritative for market observations. The Railway journal retains the decisions actually made. Late data can change a chart. It cannot create a past decision. No brokerage account or execution credentials are required.

The manifest covers 25 current tables. Journals from the original single-market Coinbase sampler also include `btc_samples` as a 26th, archival table. Import and recovery verify it in full when present. It never feeds strategy decisions. Any unrecognized table still blocks promotion.

1. **26 · Baseline.** Record the active commit, five product heartbeats, current gaps and open simulated positions. Keep one replica and the original /data mount. Confirm a fresh volume backup and enough space on both volumes. Install requirements.txt. Default LB_JOURNAL=sqlite uses the existing WAL journal. Use a private PostgreSQL service with scheduled backups and no public endpoint. Set LB_DATABASE_URL using Railway's private Postgres.DATABASE_URL reference on the application. Keep connection strings out of logs.
2. **27 · Rehearse.** Use LB_JOURNAL=validate. The service records to SQLite while a background task takes a consistent read snapshot, checks SQLite integrity, imports into a new PostgreSQL schema and rolls it back. Require lb_migration with mode validate, the full table manifest and plausible nonzero counts. A failed or missing event blocks promotion. Check worker delays, WAL growth, available space and elapsed time. The real cutover blocks startup, so allow ample margin within the Railway deployment health timeout before proceeding.
3. **Promote only after approval and successful rehearsal.** Take a fresh backup. Schedule a collection pause away from open positions. Set LB_JOURNAL=postgres and restart the sole writer. The import rechecks the latest source and verifies counts and ordered row digests in one transaction. It preserves sequence values, note order, original payload text and quote precision. No new worker starts until commit. A marker on /data and a receipt in liquidity_v1 bind subsequent starts to the same journal. Check lb_migration mode postgres on first import, lb_health backend postgres, the deployed commit, lb_deployment, archive ages, all paper clocks and the first complete post-start window. Record absent minutes during the pause separately. Never backdate trades.
4. **Operate.** Keep /healthz and authenticated /readyz. PostgreSQL health reports database size and free space on the application volume. Monitor PostgreSQL volume usage separately. Verify both scheduled backups and the daily checked SQLite export in /data/postgres-recovery. The latest two export dates are retained separately from /data/shadow-recovery. An export can lag current writes. Test restoration in isolation.
5. **Recover.** Before promotion, use SQLite if there is no marker and no committed receipt. On an ambiguous commit or an identity mismatch, stop writes and reconcile the two records in isolation. After promotion, recover the matched PostgreSQL database and volume or deploy a compatible PostgreSQL-capable application. Never restart an old SQLite-only build against the stale original. If a return to SQLite is necessary, stop all writers and use migration.export_sqlite with a new empty destination from the latest available PostgreSQL state. Verify integrity, counts, most recent events, open positions, notes and quote ordering in isolation. Preserve originals, document any lost interval and switch to a separately verified recovery volume. Do not simply remove the marker.

## Market data

- **28 · Archive.** The application supervises a child process with a separate database connection. It restarts after exit or five minutes without progress. The process shares compute and storage with the application. Archive freshness alerts remain independent.
- **29 · Reconciliation.** Save the latest distinct Coinbase REST observation per minute for seven days. Prioritize streamed matches for the first ten minutes after close. Allow usable positive-volume repairs, preserve the original minute audit, and revisit older audited gaps one four-hour slice at a time. A completely empty response counts as quiet only when every minute in the request has a matching empty audit. An unresolved wide overlap can trigger a separate short check. Missing or unaudited history stays unresolved.
- **30 · Validation.** After the primary feed passes health checks, use LB_KRAKEN_SHADOW=1 for public online USD pairs. Inspect lb_shadow_pairs, lb_shadow and lb_shadow_error. The worker excludes the last, unfinished Kraken bar, keeps seven days of observations and compares matched positive-volume closes in basis points. Exchange differences alone are inconclusive. No Kraken prices enter decisions, repairs or fills. Unset the flag to disable collection.
- **31 · Testing.** Run the commands below with a disposable local PostgreSQL server, using a loopback address. Each integration fixture removes its own random schema. Never supply a production connection.

```sh
python3 -m pip install -r requirements.txt
export LB_TEST_PG=postgresql://127.0.0.1/liquidity_test
python3 -m unittest -v
python3 postgres_replay.py -v
python3 journal_benchmark.py
```

Without LB_TEST_PG the main suite skips PostgreSQL integration cases. The replay runs 52 portable scenarios. Three SQLite-specific instrumentation and rowid cases stay in the primary suite. The synthetic benchmark uses seven days of five-second samples, a 90-day minute window with seeded decision inputs, 500,000 tape rows and five writers. It checks 15,000 ticks, four Build 18 decisions and a reverse export. Local results measure database behavior only. Validate real Railway latency, market coverage, recovery and storage before relying on the deployment.
