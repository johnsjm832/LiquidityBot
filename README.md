# LiquidityBot

Coinbase spot research for BTC, ETH, SOL, TAO and ZEC. Equity research is paused. Start with Python 3.11+ and IANA time zone data. No broker execution or autonomous promotion. See [current evidence](STATUS.md) for limitations.

## Builds 26–31 · Staged journal rollout

See the [migration and recovery runbook](JOURNAL.md) for PostgreSQL rehearsal, promotion, archive isolation, automatic reconciliation, optional Kraken comparisons and stress tests. SQLite remains the default until explicit promotion. The SQLite service and recovery instructions below describe the pre-cutover configuration only.

## Builds 21–25 · Forward comparisons

See [the experiment protocol](FORWARD.md). Use the authenticated Crypto paper trading selector for 21 (costs), 22 (regime), 23 (confirmed), 23raw and 23hour. The same identifiers work with GET /paper?build=23. Build 24 displays paired exit alternatives under each challenger, and 25 scores 20 and the challengers in a common window. Neither comparison opens additional positions. No settings, credentials or separate services are required. Existing 18–20 rows remain in place. Worker ages and decision coverage appear in lb_latency. A fresh deployment can show incomplete windows until the next complete signal clock. All results remain simulated.

## 25.1 · Feed reliability and trade verification

The service keeps a complete streamed minute through conflicting REST reads during the first ten minutes after close. Later overlaps can correct or reconfirm it. Positive-volume REST repairs of gaps and empty minutes are usable immediately. A repair never creates a retroactive decision. See the [quote audit](FORWARD.md#quote-audit--251) for sequence ordering, clock tolerance and the authenticated replay check.

One service process uses SQLite write-ahead logging on the existing mounted journal. Use the checked snapshot procedure below for recovery. Copying just the open database file can miss recent writes. Idle books skip write locks. Retry logs include SQLite error names when available, and challenger logs identify the stage.

Archive cleanup retries on the next loop after a database error. Health alerts distinguish cleanup failure, worker inactivity over 180 seconds and each product going over 180 seconds without a successful rolling REST refresh. A successful request can still contain missing minutes. Check candle coverage separately. An open position or unfinished Build 24 trial without a processed quote for over 120 seconds also triggers a warning. Quiet markets can cause these warnings.

## Phase 3 · Automatic diagnostics

After the first fully observed minute following each process start, the read-only worker emits one `lb_deployment` report. This requires a readable journal and completion of heartbeat warm-up. Find the latest report under Deployment check on the authenticated dashboard or in Railway logs. Check the deployment label and short commit, the five stream audits, the three Build 20 decisions, and any active warnings. A valid quiet minute counts as an audit. An archive repair cannot prove that the stream was complete.

Startup results remain fixed for that process. Current `lb_health` samples carry the latest settled window. Rolling warnings can include pre-restart events. `lb_alert` carries measurements for the affected portfolio, pair or worker. The separate hourly check reads Railway deployment state and telemetry to cover failures before startup. A skipped research-only build leaves the running deployment in place.

All automated diagnostics are observational. No strategy promotion, risk adjustment, order, configuration write or deployment is triggered by an alert.

## Phase 1 · Production monitoring

The authenticated dashboard shows the latest operational sample and per-book 24-hour latency. The observer runs around second 20 each minute on a separate thread using a read-only SQLite connection. It does not control the worker or change the public liveness check. No credentials, trades or raw quotes in the new events.

Railway Observability uses these JSON log fields. Use the last value per chart bucket for rolling counts and percentiles. Never sum overlapping samples.

- `lb_latency` per book covers the last hour of pair windows whose five-second deadline elapsed. Median, p95 and p99 are in milliseconds from candle close to completed decision. Read the sample size alongside small cohorts. Missed deadlines, data gaps and absent records (including downtime) are separate. Two missed or absent records combined, or p95 at least 4,000 ms with 10 or more samples, triggers a warning.
- `lb_candles` per pair counts missing positive-volume minutes, missing audits, unresolved gaps, empty minutes and repairs including corrections over 15 closed minutes with a 15-second grace. Three gaps or missing audits combined triggers a warning. Quiet minutes alone do not. The existing Coinbase ticker retry line counts reconnect attempts, which can repeat within an outage.
- `lb_health` includes oldest heartbeat age, journal and free space in decimal MB, and active issues. Warnings cover heartbeat age of 90 seconds, paper and collector inactivity over 30 and 180 seconds, failed snapshots, at most 20% free or less than 1.1 journal copies free. Check backup space before daily rotation. The headroom estimate is approximate.
- `lb_alert` and `lb_recovery` record changes once per process. Investigate gaps and worker retries before interpreting strategy results. No sample for 150 seconds means unknown on the dashboard. A stopped process cannot emit its own alert, so check deployment state and sample freshness independently.

## Streaming execution · 19.1 through 20.1

New decisions carry version stream-1. Existing journals, open positions, and the separate BTC morning study are retained. Strategy rules in 18 and 19 are unchanged. Timing and quote coverage changed, so separate these cohorts.

- Coinbase Exchange matches supply traded volume and prices. Each socket discards the minute it joined. A heartbeat crossing the minute boundary seals the preceding candle. Ignore repeated IDs, withhold incomplete candles on trade-ID gaps, and never manufacture no-trade bars. The minute audit retains the original data, exchange and receipt timestamps and reconciliation status for seven days. REST overlaps recent minutes roughly every minute and four hours roughly every five minutes. It can correct the archive but cannot change recorded decisions. A chart can reflect later corrections. No claim of lossless delivery.
- New decision processing wakes on closed candles. Require a decision under five seconds after the UTC boundary and an entry within 15 seconds of that same boundary. Missed windows stay skipped. The worker checks received ticker updates roughly every 400 ms. A two-minute SQLite buffer preserves intra-sample quotes. Older outage recovery uses the seven-day five-second sample archive. Trades can still gap. The dashboard shows median and nearest-rank p95 and p99 for completed decisions, skipped pair windows separately, and time to entry on fills. These stats exclude downtime where no row was written.
- Each portfolio reports 24-hour net, doubled-fee stress and estimated spread versus quote midpoints. Fees remain illustrative at 10 bp per side. The spread is already reflected in fills. Matched results pair closed, gap-free BTC, ETH and SOL trades with identical decision boundaries in 18 and 19. They do not match prices, account for unmatched opportunities or establish causality. The same-entry Build 19 replay tests exiting on a cross below fee breakeven after reaching one initial stop distance in profit. It uses the next observed qualifying bid, so losses remain possible. No rescheduling of later positions.
- Select Build 20 on the dashboard or GET /paper?build=20. Its independent simulation applies the same per-book caps to BTC, ETH and SOL. At each minute close consider six complete bars per eligible timeframe. Prefer hourly volume breakouts, then 15-minute retests, five-minute sweeps and one-minute volume breakouts, only on their own boundaries. Veto BTC downtrends. Target two average bar ranges, initial stop one range. Arm a fee-adjusted stop after one range and enough profit to cover costs. Timeouts are 120, 60, 30 and 15 minutes respectively. Retain non-trade decisions seven days for this higher frequency book. ZEC stays on 18 and TAO stays on 19.

## Build 19 · Adaptive paper portfolio

The dashboard opens on Build 19. Its selector switches to Build 18 for comparison, including active ZEC paper trading. GET /paper?build=19&pair=TAO-USD is authenticated. Omitting build retains the original API. ZEC runs only in Build 18 and TAO only in Build 19. Both versions use independent simulated budgets with the same limits and fill model. Never sum their equity or measure improvement by comparing unmatched histories.

Every 15 minutes, use the last minute, five-minute candle, six quarter hours and rolling hourly trend. BTC context and common markets require full coverage. TAO requires at least 12 actual traded minutes per quarter hour and all last five minutes, without filling blanks. Thin trading or an outage can still distort extrema. Compare the average range of the latest two quarters with the prior four. Over 1.3 times is expanding and under 0.7 contracting.

BTC, ETH and SOL score sweeps, retests and momentum. TAO instead tests a revisit of the first four bars' low after the fifth trades at least one average range above it. The sixth must touch within a quarter range or lower, recover above support and close green, with positive five-minute confirmation. No fixed cycle length is assumed. TAO uses decimal prices for its inclusive high and low comparisons. The dashboard separates legacy trades from `reclaim-decimal-1`. Earlier results remain in portfolio totals and risk limits, but cannot affect the new TAO score.

Score starts at 30 for a pattern. Add 15 for aligned hourly trend, 15 for a green five-minute candle, 10 each for a green minute, BTC outside downtrend, outperforming BTC and matching volatility. Fades favor stable ranges, breakouts favor expansion. At least 20 gap-free prior closes in the same pair, rule, trend and volatility bucket allow up to five points either way from ten times mean net R rounded across the last 50 matches. No future outcomes or cross-version history. Select the highest score, require 70, veto altcoins when BTC trends down.

Use the nearest overhead high as a liquidity proxy with 1–3 initial risk units of room. Reject less than one. With no overhead level, target 2.5 units in expanding volatility or two otherwise. Trail one original stop distance behind the best observed bid after a one-unit gain. Time limits are 30 minutes in contraction, otherwise 90 in an uptrend or 60 elsewhere. Sampled fills can miss intrabucket moves. See STATUS.md for the TAO diagnostic.

## Build 18 · Original forward control

The authenticated dashboard shows the shared experimental portfolio above the independent BTC morning benchmark. Choose a pair and a recorded entry to inspect the one-minute candles, fill prices, stop, target, exit and net result. The strategy journal groups cumulative realized results by market and rule. The selector shows up to 100 recent trades per market. The SQLite paper18 table keeps all decisions by UTC bar end and pair. Each decision progresses to at most one position. No broker credentials, submissions or automatic promotion.

- At each UTC quarter hour, assemble six closed 15-minute bars from 90 consecutive positive-volume Coinbase minutes. Require inputs including BTC context before the five-second deadline. Missed windows and incomplete inputs never generate backdated entries. A full service outage can leave windows absent. Archive refresh and feed delays count against the window.
- Use the Build 17 signal definitions. BTC tries a sweep then a breakout retest, ETH requires a retest and a greater one-hour return than BTC, ZEC tries a sweep then momentum, and SOL requires momentum. First match wins. The trailing hour is up or down if its signed price change exceeds the average range of its four bars in that direction, otherwise it is ranging. Reject altcoin entries when BTC is down, sweeps in local downtrends and momentum outside local uptrends. These filters are hypotheses.
- Within 15 seconds of the bar boundary, take the first eligible observed ask with both exchange and receipt times after the decision. From 25.1, reject receipt minus exchange time outside −2 to 5 seconds. Both timestamps must be at most five seconds old at entry processing. Exit at the first eligible later sampled bid to hit the stop, target or 60-minute timeout. No interpolated fills. Each side costs an illustrative 10 bp plus the observed bid/ask effect. Depth, latency beyond sampling and actual account fees are unmodeled. Stop distance is the average range of the six bars, target twice this distance before costs. A bid can gap through the stop. Missing quotes keep the position open until an eligible bid arrives. Gaps over 60 seconds are flagged and included in net results. Quote retention is seven days. Candles can lag fills and roll off after 90 days.
- Fixed $10,000 reference. Risk up to $25 including modeled fees per entry, $2,500 per position, $5,000 total entry exposure, one open trade per market and two overall. The $100 UTC daily budget reserves the greater of planned risk or actual loss for each open or same-day closed position, including carryovers. Wins never replenish it. Gaps can exceed planned losses. Each cycle settles open positions first. Earlier observed signals then have priority, with pair name breaking ties. Reject overlapping settlement timestamps. Limits apply to this simulation independently from the morning control.
- Authenticated GET /paper accepts pair (e.g. BTC-USD) and optional bar (UTC epoch seconds). Use the worker heartbeat in /readyz for liveness. Records survive redeploys on the existing volume. No order actions are exposed.

## Railway observation service
Production uses the root Dockerfile and Railway service settings. Preserve /healthz with a 60-second deployment timeout and restart on failure with three retries. Keep one replica and the existing journal mount. Production watches every change except the isolated research_lab and .railway directories and AGENTS.md. The TypeScript configuration in .railway is for repository-only sandboxes. Never apply that test stack to production.

Install requirements.txt for the service and stream tests. Use one replica with a persistent /data mount, HTTPS and DASHBOARD_PASSWORD (16+ characters, login research). Coinbase uses public market data. No account or broker orders. The Docker build includes smoke tests.

- Authenticated /markets returns all five USD tickers. /btc remains a BTC-only compatibility route. Quotes older than 15 seconds are hidden. crypto_quotes samples the first valid update per product per five-second receipt bucket, retained seven days. Trade-associated quotes are not order book depth.
- crypto_minutes stores streamed and REST-reconciled one-minute USD candles. Overlapping four-hour windows refresh about every five minutes. A persistent cursor requests up to 30 days on initial backfill. Keep 90 days rolling. Requests do not fill absent candles with synthetic prices. Check timestamp continuity before any test. Outages beyond four hours may require separate recovery.
- /healthz checks process and collector heartbeat. Authenticated /readyz also checks quote and archive freshness for each product and the BTC benchmark. A quiet market may report a stale quote. The dashboard shows rolling candle counts.
- The dashboard distinguishes forward observations from replay and the independent Build 15 historical table. See STATUS.md for timing and portfolio rules. SPCX never enters a position.
- The latest snapshot per symbol/day lives in sessions. bar_log and events retain source inputs, changes and decisions. An older session refreshed after upgrade is archived as a legacy event without guessing its original receipt time.
- After 12:05 New York time the collector creates a checked SQLite snapshot under /data/shadow-recovery and retains two dates. These local copies cannot protect against loss of the entire volume. For recovery, copy a snapshot to an isolated directory, run PRAGMA integrity_check on that copy and verify events and notes before considering any replacement. Never overwrite a running journal.

## Offline research

```sh
python3 -m unittest
python3 prepare.py
python3 lab.py clock
```

Tests without private inputs skip dataset-dependent cases. The second command verifies all 196 pinned files, including their expected periods, digests and session layout. The third runs the deterministic clock control across 273 calendar days. It creates a private results directory and does not select a strategy.

To populate a clean checkout use `python3 prepare.py --from-cache /absolute/path/to/data` with the original authorized cache. To request missing files from Binance and Alpaca, `python3 prepare.py --download` uses the IEX feed with APCA_API_KEY_ID and APCA_API_SECRET_KEY from the local environment. See [Alpaca historical bars](https://docs.alpaca.markets/reference/stockbars). Keep credentials out of source control. Restoration rejects revisions and never replaces a file. If an upstream provider revises data, preserve both versions separately and review the proposed manifest before changing pins. The direct Alpaca downloader has been tested with fixtures and reconstructed provider rows, not authenticated end to end.

The lab requires the pinned core bars only. The older regression studies and quote audit use separate provider inputs. No raw market files or private run ledgers are checked in. See [strategy interface](#strategy-interface) and [offline experiments](#offline-experiments) below.

## Earlier research

## Reproduce

Run from the repository root with Python 3.11+.

```sh
python3 -m unittest -v
sh smoke.sh
```

The optional network check uses curl and temporary storage to test three pairs across the January 2025 timestamp change. For one local archive, keep its matching .zip.CHECKSUM beside it and run:

```sh
python3 audit.py data/BTCUSDT-1m-2025-01-01.zip
```

The CLI returns JSON and exits nonzero on failure. It checks the provider digest, ZIP member, 12-column layout, UTC open and close times, 1,440 consecutive minutes, positive consistent prices and nonnegative volume. Other fields are ignored. A matching digest confirms file consistency, not independent price accuracy.

Each completed three-bar window counts a bullish gap if the last low exceeds the first high, or a bearish gap if the last high falls below the first low. Windows reset at UTC midnight. These are raw observations without sweep, displacement, mitigation or execution filters.

See [status and roadmap](STATUS.md) and [workspace guide](AGENTS.md).

## Multi-day coverage and sweep research

Use Python 3.11+ with system IANA timezone data. Run `python3 replay.py` for the pinned regression samples. It uses curl to download 36 daily archives and their checksums to temporary storage. A provider revision fails the replay. Investigate changes before updating sample_pins.json.

For a local directory containing daily ZIPs and checksums:

```sh
mkdir -p reports
python3 sessions.py data 2025-03-08 2025-03-10 BTCUSDT TAOUSDT ZECUSDT --hours 20 2 3 8 9 12 > reports/first.json
python3 sessions.py data 2025-03-08 2025-03-10 BTCUSDT TAOUSDT ZECUSDT --hours 20 2 3 8 9 12 --pins reports/first.json > reports/repeat.json
cmp reports/first.json reports/repeat.json
```

Dates are inclusive. Each requested symbol must have exactly one archive per UTC day anywhere below the root. Other dates and symbols are ignored. Pins bind input files only. Compare full reports to detect rule or output changes.

The six integer hours specify Asia, London and observation windows in New York local time, start inclusive and end exclusive. These example hours are regression inputs. Asia starts the previous evening. All windows must fit in the same UTC file year-round. The first window begins at 20 or later, and observation ends by 19. The repeated autumn hour counts twice. Spring skips the missing hour.

After reference windows close, a high sweep requires a strict breach and a close below that high on the same bar. A low sweep reverses those inequalities. Count only the first per session and side. A single bar can mark multiple levels with no inferred intrabar order. Confirmation time is the next minute boundary. Counts are descriptive and cannot establish profitability.

## Post-sweep event study

Run from a clean checkout with curl, Python and timezone data installed. Supply a positional directory after study.py to use already downloaded ZIPs and checksums offline. Use a flat directory for this command.

```sh
mkdir -p reports
python3 study.py --hours 20 2 3 8 9 12 --ttl 30 --horizon 15 > reports/study.json
```

These parameters are test inputs. The sample dates are selected for engineering checks. No performance threshold was used to select these rules.

1. Combine same-minute, same-side sweeps per symbol. Exclude simultaneous high and low events. Different sweep times remain independent hypotheses and may overlap.
2. A low sweep starts a long hypothesis and a high sweep starts a short hypothesis. Require all three gap candles to start at or after sweep confirmation. Use only the first qualifying gap per method.
3. FVG tracks a gap in the reversal direction. IFVG tracks an opposing gap until a candle closes strictly through its far boundary in the reversal direction. Earlier touches do not consume the opposing gap. A retest must occur on a later candle.
4. At the first retest, a wick beyond the far boundary invalidates the setup. Otherwise require a close strictly back outside the near boundary in the reversal direction. A touch without that close consumes the setup as mitigated. No retry. A qualifying retest at the deadline counts. Other open setups expire at the earlier of the supplied lifetime or observation window end.
5. Times are UTC seconds at candle close. Each markout links to a zero-based trial index in the same archive. It measures the signed close-to-close change in basis points over the requested minutes, using the confirmation close as reference. Missing end prices produce null. Follow-up can extend beyond the watch window within the UTC file.

Markouts describe subsequent market movement. They assume no fills, fees or position sizes. Overlapping observations can share the same price path. Do not aggregate them into portfolio returns.

## Offline execution scenarios

Run both commands from the repository root. To use local files, add the positional argument data immediately after simulate.py. With no directory, each command downloads the selected archives into temporary storage. The pinned integration test runs when local archives are present.

```sh
mkdir -p reports
python3 simulate.py --hours 20 2 3 8 9 12 --ttl 30 --hold 30 --fee 5 --spread 2 --slip 1 > reports/base.json
python3 simulate.py --extension --hours 20 2 3 8 9 12 --ttl 30 --hold 30 --fee 5 --spread 2 --slip 1 > reports/extension.json
```

The first command uses the original sample. The second uses November 4–10, 2025 alone. These are engineering scenarios. All time windows and costs are illustrative.

- Enter at the next minute open after confirmation with zero modeled latency. Use the sweep candle extreme as the stop. Reject an entry at or beyond its stop or a nonpositive target. No stop monitoring occurs before entry.
- One position per symbol. Reject simultaneous opposing confirmations. Combine simultaneous eligible same-direction confirmations using the earliest sweep for the stop. Each contributing sweep can fund only one entry. Ignore new confirmations while a trade is open. Different symbols can overlap.
- Set a gross 2R target. One R is the absolute entry-to-stop distance. At each open, adverse gaps fill at the open and favorable gaps are capped at target. If neither level was crossed at the open, a bar touching both levels counts as a stop. Exit at the last close of the holding period or observation window, whichever comes first. Entry at cutoff is excluded.
- Costs in basis points apply to each side's raw price. The per-side rate is fee plus half the full spread plus slippage. Gross and net R are sums of unit-risk observations. No compounding, account sizing, quote data, borrowing, tick rounding, queue or liquidity model. Shorts on spot bars are hypothetical. Actual fills could differ materially.
- Ledger times use UTC seconds. Exit times identify the bar containing the exit. Trial indices refer to the corresponding day's signal list. Every confirmed trial contributes to one trade or one skip reason. To repeat cost stress checks, set spread and slip to zero and use 0, 3, 7 or 12 as the all-in fee per side.

## Build 5 comparison

Run `mkdir -p reports && python3 research.py > reports/comparison.json` with curl to download nine verified monthly archives in temporary storage. To reuse local ZIPs and their matching .CHECKSUM files, run the following from the project root.

```sh
mkdir -p reports
python3 research.py data/monthly > reports/comparison.json
python3 -m unittest
```

The 90 consecutive UTC dates cover December 2025 through February 2026. Each month is digest-pinned and checked for one complete CSV with the correct number of days. Every UTC day passes the same minute validation used by the daily importer. February and the preceding two months use separate ledgers and separate control pools. Both periods have been inspected.

### Research design

- Fixed example windows are 20–02, 03–08 and 09–12 New York time. Use a 30-minute setup lifetime, 30-minute hold and gross 2R target. The example cost is 5 bps fees, 2 bps full spread and 1 bp slippage, or 7 bps per side.
- Baseline combines both methods. Single-method scenarios replay each independently before applying overlap checks. Their trades can overlap across scenarios. Delayed entries move the reference open forward one minute, keeping the original stop. No interim cancellation is assumed. The screen excludes planned round trips costing more than 0.25R at the more expensive of the target and stop. Gaps can still exceed the estimate.
- The illustrative sizing overlay starts each scenario with 10,000 quote units. Reserve up to 0.25% per trade including estimated stop costs, with a 25% notional cap per symbol and a 1% cumulative daily planned-loss budget. Use fractional units, no risk recycling and fixed starting capital. Simultaneous reservations use symbol order. Three symbols can overlap. Actual losses can exceed reservations on gaps. This overlay leaves the raw unit-risk ledger intact.
- For each trade, use the nearest of seven prior days in the same split and symbol at the same New York minute with no reference sweep confirmed in the preceding 30 minutes including the entry boundary. Repeat sweeps count. Copy the direction and percentage stop width and apply the same exit rules and costs. Compare matched_r against control_r only. Controls may be reused. They test timing against a simple alternative and do not isolate a causal effect.
- This is a bar-based study. Entry filters observe the modeled open, actual spreads and liquidity are unknown, and short positions remain hypothetical. No broker connection or deployable trade recommendation is involved.

## Build 6 · active universe

New work covers QQQ, SPY and BTC only. Earlier builds retain their original regression fixtures. Run `mkdir -p reports && python3 core.py development > reports/dev.json` and repeat with `validation` for the later period. Source files stay local. See core_results.json for the measured summary without private inputs.

The research window runs from 09:30 through 11:59 New York local time. Equity dates follow the Alpaca trading calendar. BTCUSDT uses the same clock reference on every calendar day, including weekends. Require all 150 ordered, positive-volume one-minute bars. Dropping incomplete mornings can bias the sample toward higher activity.

- For Alpaca raw IEX bars, use data/iex/YYYY-MM-DD.csv with SPY rows then QQQ rows. Headerless fields are symbol, UTC open seconds, open, high, low, close, volume and bar VWAP. The pinned export uses comma separators, JSON number formatting, LF between rows and no trailing LF. Data are single-venue. Market-wide execution quality remains unknown.
- For Binance spot use original BTCUSDT-1m-YYYY-MM.zip monthly files in data/monthly for December 2025 through February 2026 and data/later for March through May 2026. BTC turnover comes from quote volume. core_pins.json records the exact input digests for both sources. Missing or changed files stop the run.

### Experiment

Each method runs once per eligible morning at most. The opening range spans 15 minutes. Signals use completed bars through 11:28. Efficiency equals the absolute 15-minute net move divided by the sum of absolute minute moves. A value of 0.4 or higher labels a trend. Lower values or a flat path are mixed.

- Breakout follows the first close strictly outside the opening range.
- Momentum follows a trend moving at least half the opening range and closing on the same side of cumulative session VWAP as the move.
- VWAP reversal fades a deviation of at least half the opening range when the latest close moves toward VWAP.

Use the next open, a stop distance of half the opening range, a gross 2R target and a 30-minute maximum hold. Apply the existing adverse gap and stop-first rules. The sensitivity run waits one more minute. Illustrative all-in costs per side are 1 bp on ETFs and 7 bps on BTC. Simulated shorts ignore borrow availability and fees. Each method is a separate scenario. Do not add the results across methods.

Selected after development and frozen before validation, the SPY test keeps mixed breakouts, QQQ keeps trending VWAP reversals and BTC keeps VWAP reversals with modeled worst planned round-trip cost at most 0.25R. Both periods are now inspected. Further calibration needs a new evaluation period.

## Build 7 · quote and coverage audit

Run `python3 calibration.py` with local provider files. For the aggregate output, see calibration_results.json. The history split adds September through November 2025 using the same ETF file format and BTC monthly ZIPs under data/earlier. The first three months are a retrospective stress test. June through August 2026 remain reserved for a subsequent evaluation.

The primary analysis keeps the original complete-morning rule. The separate partial-day analysis stops at the first missing minute. It requires every bar from 09:30 through the entire possible 30-minute hold, including after any early stop or target. A gap inside this interval disqualifies the trade. No candle is invented. Partial sessions are reported separately because the selection rule changed after seeing the data.

### Recreating the ETF quote sample

Use Alpaca raw IEX observations for March–May 2026, applying the frozen Build 6 filters with zero extra delay. Include the additional eligible partial sessions. Keep provider data outside Git.

- data/quotes/validation.json maps SYMBOL-UNIXSECONDS to the latest regular two-sided IEX quote at or before the entry minute boundary or scheduled timeout boundary. Query the preceding five seconds with descending sort and limit one. The audit rejects snapshots older than one second, dated after the decision, locked, crossed, missing size or outside IEX.
- data/quotes/triggers.json maps SYMBOL-ENTRYSECONDS to an object containing hit and quote. Retrieve trades in ascending order for the modeled exit minute. Keep the first IEX print crossing either level, then request the latest quote at or before that print. Preserve UTC timestamps including fractional seconds. The print must agree with the simulated exit side. This is a timing proxy. A trade print, especially an odd lot, does not prove our order could fill there.
- For each matched trade, retain the original entry and exit price references and subtract half the observed spread on each leg instead of the original flat cost. The stressed column adds another 0.5 basis points per side. These are sensitivity scenarios. Trade prices may already include some spread. Order latency, depth, fees, market-wide best prices and borrow remain unverified. BTCUSDT stays separate from BTC/USD.

## Strategy interface

Use engine.Signal and implement a deterministic function taking a symbol and an immutable tuple of closed minute bars. Return None or Signal(side, distance, hold, reward). Distance is a positive Decimal in price units, side is 1 or -1, hold is an integer number of minutes and reward is a positive Decimal multiple of the stop distance. The engine has no brokerage functions.

By default the simulator accepts longs, sizes whole ETF shares and fractional BTC, and limits risk to 0.25% of opening equity per position with a 1% cumulative daily planned-loss budget. Per-instrument and total entry notional caps are 25% and 50%. ETF and BTC example costs are 1 and 7 bps per side. These are scenario inputs. Opening gaps can exceed planned losses. Positions already open remain active after a loss limit. No risk budget is recycled.

Signals are considered after each close while flat, in alphabetical order at simultaneous timestamps. Optional delay shifts entry forward in whole minutes. The opening price determines simulated size and levels, an idealization. Every minute from session start through planned exit must be available. Missing data censor outcomes and are reported separately. Only opening prices are used for current-bar sizing. Intrabar exits use the existing conservative rules. Positions close by noon New York time.

## Offline experiments

Run `python3 lab.py clock` with the local ETF and BTC bar files. The clock control is a plumbing test. Implement new pure callbacks in strategies.py, register each with a unique name and run `python3 lab.py NAME`. Use a fixed strategy implementation across the three previously seen periods. No training or future observations are provided to the callback. Use trusted local code only.

Each period starts with separate illustrative capital. The default, one-minute delay, doubled cost and complete-session scenarios use identical source observations. The primary run permits contiguous prefixes with full planned horizons. Compare it with the complete-only scenario to detect sensitivity to missing bars. Treat the marked validation period as previously seen. The runner blocks data on or after June 1, 2026.

The printed directory under reports/lab contains run.json with input fingerprints, parameters, per-trade ledgers and daily equity curves, and summary.json for reporting. Identical runs reuse the same content address and reject altered results. Summary metrics include per-symbol net P&L, profit factor, drawdown at daily closes and descriptive 95% intervals for mean daily P&L using 1,000 seeded circular five-day block resamples. Intervals include idle days, assume similar conditions and ignore model selection. They are not a test of profitability. The system makes no automatic promotion decisions.

## Build 11 · instrument-specific tests

Read [the frozen protocol](BUILD11.md) first. Run `python3 experiment.py` on the prepared lab dataset. The command emits the [aggregate comparison](build11_results.json) and writes the joint ledger under reports/lab. The contextual callback is the proposed strategy. The unconditional callback trades all eligible mornings at the same time using identical risk and holding rules. The two include overlapping dates by design. The independent screens use separate accounts by symbol. Joint results use all risk caps concurrently and reset capital at the beginning of each period.

Each reported R divides simulated P&L by stop distance times units. The advantage interval measures mean net R on selected trades minus mean net R across all eligible control trades, using 2,000 paired circular five-day block resamples stratified by period. It includes calendar days without fills in the resampling frame. This is descriptive, with no correction for repeated research. The baseline costs are illustrative.

### Supplemental spread audit

Run `python3 spread_check.py` with data/quotes/build11.json, a private input keyed by QQQ entry time in Unix seconds. Each record contains entry and exit IEX snapshots and a hit trade for price-triggered exits. Use the latest quote at or before 10:00 New York and the scheduled exit boundary. For triggered exits use the first trade crossing a stop or target in the modeled exit minute and the latest quote at or before that trade. Use regular, uncrossed, two-sided quotes no more than one second old. Expose unmatched observations. No BTC or ETF cross-feed substitution.

[Spread sensitivity](build11_spreads.json) replaces flat costs with half of each observed spread. The stressed case adds 0.5 bp per side. Extreme snapshots remain in the primary estimate. The four maximum-entry-spread cuts were examined after the results and are descriptive only. Every exit cost remains in its subset. IEX is one venue. Trade-based reference prices can already incorporate spreads. These scenarios cannot establish actual fills or consolidated market costs.

## SpaceX pilot

Run `python3 spcx.py` to audit the separate local raw IEX export under data/spcx. Use one YYYY-MM-DD.csv per pinned date, matching the existing ETF format with SPCX only. The sample covers 09:30–11:59 New York time, September 1 through December 18, 2026. Use spcx.panel() with lab.replay for a separate complete-session experiment. No active setup, calibrated execution cost or portfolio allocation is assigned to SPCX.
