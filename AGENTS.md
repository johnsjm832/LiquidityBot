# Working agreement

Read STATUS.md first. Active Coinbase research covers BTC, ETH, SOL, TAO and ZEC. Keep older QQQ, SPY, BTC and isolated SPCX studies unchanged for regression. Load only relevant files.

| Task | Entry point |
| --- | --- |
| QQQ independent evaluation | holdout.py, holdout_pins.json, holdout_results.json, test_holdout.py |
| Isolated historical comparisons and Railway forks | research_lab/README.md, research_lab/compare.py, research_lab/test_compare.py, .railway/railway.ts |
| Production observability and alert thresholds | telemetry.py, test_telemetry.py, service.py, dashboard.html |
| Forward challengers | benchmark25.py, test_benchmark25.py, trial24.py, challengers.py, test_challengers.py, paper.py, paper.html, FORWARD.md |
| Streaming OHLCV, timing, matched fills, Build 20 | live_bars.py, timing.py, test_timing.py, paper.py |
| TAO lag study on Binance proxy | cycles.py |
| Adaptive paper rules and TAO diagnostic | flex.py, test_flex.py, tao_study.py |
| Four-market forward paper simulation | paper.py, paper.html, test_paper.py, service.py |
| Coinbase event study and paired SOL test | BUILD17.md, SOL17.md, crypto_screen.py, test_crypto_screen.py, crypto_screen_results.json |
| Continuous crypto candles and backfill | crypto_history.py, test_btc_stream.py |
| Coinbase public ticker | btc_stream.py, test_btc_stream.py, requirements.txt |
| Railway journal migration and recovery | JOURNAL.md, journal.py, migration.py, test_journal.py, postgres_replay.py, journal_benchmark.py |
| Archive supervision and independent Kraken observations | archive_worker.py, crypto_history.py, validation_feed.py, test_journal.py |
| Railway shadow journal | monitor.py, dashboard.html, service.py, test_service.py, Dockerfile, README.md |
| Shadow decisions and shared limits | forward.py, test_forward.py, engine.py |
| Instrument-specific candidates | adaptive.py, adaptive_results.json, test_adaptive.py |
| Shadow review and paper snapshot | shadow.py, test_shadow.py, review.html |
| Historical chart and review notes | visual.py, review.html, test_visual.py |
| Paired exit comparison | exits.py, exit_results.json, test_exits.py |
| SpaceX pilot coverage | spcx.py, spcx_pins.json, test_spcx.py |
| Build 11 frozen rules and screens | BUILD11.md, strategies.py, experiment.py, test_experiment.py |
| Supplemental QQQ spread stress | spread_check.py, build11_spreads.json |
| Pinned dataset verification and restoration | prepare.py, test_prepare.py |
| Repeatable runs, metrics and strategy registry | lab.py, strategies.py, test_lab.py |
| Strategy interface and portfolio simulation | engine.py, test_engine.py |
| Historical spread and gap checks | calibration.py, test_calibration.py, calibration_results.json |
| Active universe and session inputs | core_data.py, core_pins.json |
| Instrument-specific comparison | core.py, test_core.py, core_results.json |
| Source rules and pattern definitions | audit.py |
| New York session levels and sweeps | sessions.py |
| Post-sweep state transitions | signals.py |
| Event study and forward observations | study.py |
| Offline execution scenarios | simulate.py, extension_pins.json |
| Split comparison, controls and position sizing | research.py, monthly.py, monthly_pins.json |
| Regression tests | test_audit.py, test_sessions.py, test_signals.py, test_simulate.py, test_research.py |
| Pinned multi-day checks | replay.py, sample_pins.json |
| Real archive checks | smoke.sh |
| Usage | README.md |

Development owns code, tests and evidence updates. Run python3 -m unittest -v before submitting changes. Update this index when adding modules. Keep private settings, raw market data and account information outside Git.

Reporting is read-only. Cite the branch, commit, observation time and data window. Distinguish test results from deployed health and market performance. Mark inaccessible infrastructure unknown. Never infer continuous monitoring from a manual run.

Keep research independent of brokers. Do not add order submission or deployment as part of data research.

For each development increment, implement and test on a separate branch. Before each commit, review the proposed diff twice. Check correctness and isolation first, then reproducibility and regressions. Repeat both reviews after edits. Confirm the remote files match the tested versions and merge only the reviewed commit. Verify the merge on main. Record new hypotheses separately from fixed controls.
