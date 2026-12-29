# Research status · 2026-12-29

## Build 25.1 · Execution evidence

Compare new fills separately from older data. Receipt-ordered, sequence-aware quotes can change simulated exits when timestamps tie, regress or differ slightly between clocks. Eligible new Build 20–23 trades have an ordered quote digest and a [read-only verification route](FORWARD.md). The original positions, decisions and trade history remain in place. No new strategy hypothesis, fee change or promotion. Local regression cases exercise clock drift, tied receipts, gaps, revised candles, archive contention, snapshot integrity and partial evidence. These checks establish no market edge.

## TAO precision · reclaim-decimal-1

Build 19 now compares both inclusive TAO boundaries in decimal arithmetic. Old rows remain untagged and frozen. New TAO decisions carry a separate signal version, independent of the stream timing version. Only closed, gap-free outcomes of the new TAO version can influence its prior score. Exposure and daily limits remain shared across versions.

On the pinned Coinbase sample the November 30 08:15 UTC bounce meets its threshold exactly. The November 24–December 13 raw setup count increased from 49 to 50, with mean one-hour return −41.78 bp after illustrative 20 bp costs. December 14–23 stayed at 22 events and +6.57 bp. The Build 19 table below records the original result. No threshold was recalibrated and the research filter remains offline.

## Builds 19.1–20.1 · Streaming paper cohort

Use stream-1 only for timing and matched analysis. Leave prior rows and Build 18/19 rules intact. Build 20 is an experimental independent portfolio. No live orders. See README.md for timing censoring and costs.

TAO periodicity diagnostic via python3 cycles.py. Separate checksum-verified Binance TAO/USDT and BTC/USDT proxy, never mixed with Coinbase USD. Non-overlapping four-hour returns from consecutive UTC minutes. Correlate returns with lagged returns within each block. Parentheses show correlations after subtracting that block's fitted BTC exposure. This is descriptive and cannot be used as a forward signal.

| UTC dates | Bars | 4 h | 24 h | 168 h |
| --- | ---: | ---: | ---: | ---: |
| Dec 2025–Feb 2026 | 540 | .009 (-.056) | -.047 (-.035) | -.025 (-.079) |
| Mar–May 2026 | 552 | .080 (.061) | -.009 (.039) | .018 (-.045) |

Weak, inconsistent linear recurrence. Six months include few weekly cycles. No fixed schedule added. This does not rule out nonlinear patterns or different behavior on Coinbase.

## Crypto pivot

## Build 19 · Experimental, paper only

BTC, ETH and SOL run in the original Build 18 control and separately in Build 19. TAO-USD runs only in Build 19. ZEC-USD is active again exclusively in Build 18 with the original sweep and momentum rules. Preserve the BTC morning benchmark and frozen historical universes. Equities remain paused. No broker routing.

TAO diagnostic on Coinbase Exchange via Firecrawl, November 24–December 23 2026 UTC. 2,871 of 2,880 native quarter-hour bars. Run python3 tao_study.py on the private, headerless Build 17 format file data/build17/TAO-USD.csv (SHA-256 a20a379859f00ddb813c10033515b6e46a63300efbbbc6737b0eca0f77694f4f). The initial bounce defined by the prior close produced one event. Switching to its high after inspecting the sample makes both periods exploratory. No independent validation.

| Dates | Events | Gross bp | Other days same clock bp | Net at 20 bp |
| --- | ---: | ---: | ---: | ---: |
| Nov 24–Dec 13 | 49 | -20.82 | -7.18 | -40.82 |
| Dec 14–23 | 22 | 26.57 | 5.47 | 6.57 |

Non-overlapping one-hour next-open proxies with contiguous candles. This tests the raw reclaim pattern only. No evidence yet for fixed periodicity or profitability. Separately 224 of 240 minute bars were observed Dec 25 10:00–13:59 UTC. Log coverage and compare forward fill rates before interpreting returns. Compare common markets over matching times, not all-time totals. TAO competes for slots only in Build 19.

## Build 18 · Experimental paper portfolio

BTC, ETH, ZEC and SOL share a long-only simulation. These are new conditional hypotheses for forward observation. The unfiltered Build 17 rules failed their cost checks. There is no claim of edge. Keep the old BTC morning control separate. See README.md for entry timing, costs, risk and gaps. Preserve version 18 decisions across restarts and separate later rule changes from this cohort.

## Build 17 · No rule advanced

[Screen protocol](BUILD17.md) · [SOL follow-up](SOL17.md) · [Results and input hashes](crypto_screen_results.json)

Coinbase Exchange data retrieved December 25, 2026 around 10:46–10:50 UTC. The 30 days ending December 23 had 2,871 of 2,880 quarter hours in common. Exclude windows spanning the December 19 gap. These are native 15-minute candles, not a minute-level coverage claim. A separate four-hour minute audit on December 25 returned 240 bars per product. The 185 Railway log samples are sparse trade-associated spreads, not historical execution costs.

All 16 long-only discovery means fell below the illustrative 20 bp round-trip hurdle. The table reports mean basis points per event on December 14–23. Costs include hypothetical fees, spread and slippage. Actual account costs are unknown. These are candle proxies, not portfolio P&L.

| Market and selected rule | Events | Gross | Same-clock control | Net at 20 bp |
| --- | ---: | ---: | ---: | ---: |
| BTC retest | 21 | -8.59 | -5.58 | -28.59 |
| ETH retest | 20 | 4.74 | 5.37 | -15.26 |
| ZEC momentum | 34 | 3.88 | 8.51 | -16.12 |
| SOL momentum | 42 | 9.82 | -3.52 | -10.18 |

ZEC gross drops to -29.62 bp without its largest event. SOL beat its clock control in both periods but its check median was negative. The paired SOL follow-up used 89 and 76 earlier entries. Moving from one to four hours took gross from -1.77 to -15.12 bp and from 1.06 to 1.05 bp respectively. Retire both versions. Treat all evaluated dates as consumed for these hypotheses. Keep BTC shadow rules unchanged. A future test could condition entries on prior BTC trend with a fresh period and a matched control. Do not optimize these dates.

### Reproduction

Run `python3 crypto_screen.py --check` with the private snapshot in `data/build17`. Omit the flag for discovery only. Numerical return and spread fields are basis points. Compare SHA-256 values before interpreting a replay. Retain the original cache outside Git. Missing private files prevent an exact replay.

- Headerless Coinbase Exchange candles obtained through Firecrawl, sorted by ascending UTC epoch seconds, open, high, low, close, base volume. File names are PRODUCT.csv (for example BTC-USD.csv). Request 900-second buckets from November 24 through December 23 UTC inclusive. sep-SOL-USD.csv and oct-SOL-USD.csv use the two SOL17 windows.
- minute-PRODUCT.csv uses 60-second candles on December 25 from 06:45 through 10:44 UTC. spreads.csv contains UTC log epoch seconds, product and USD spread in chronological order, from Railway ticker-active messages between 06:54 and 10:45 UTC (exclusive end), deployment 17955ca1-f306-410f-af9c-dc24af92a981. The log time and matching minute open only approximate the quote-time midpoint.

## Coinbase BTC-USD ticker · December 24

Public ticker and heartbeat subscription with reconnect backoff. Quotes are observational. Missing ticker data degrades readiness without stopping candle collection. No changes to model timing or cost assumptions.

## Feed checks · December 23, 2026

Only the continuous prefix drives decisions. Absent counts missing timestamps. Excluded counts later candles withheld from the simulation. A gap before an outstanding decision or exit is unresolved. Closed windows retry after five minutes. The dashboard reports missing variable names and HTTP status without credential values.

## Railway shadow service

Shadow version 2. Minute collection from 09:30 to noon New York time. BTC uses Coinbase BTC-USD and a typical-price VWAP approximation. See README.md for Railway configuration, health and recovery.

Use each original closed bar, including turnover. Preserve provider changes separately. An evaluation first observed within its decision minute schedules the following minute's open. Later discovery is replay only. Fill prices are candle proxies. Settle on the first observed stop, target or 30-minute timeout. Unresolved gaps stay visible. Shorts remain disabled and SPCX remains observation only.

All active instruments share one daily 10,000-unit simulated portfolio per mode. The journal serializes sizing in receipt order and reserves same-minute exits through the minute. Position size, portfolio exposure and daily planned loss share the existing engine limits. Skip targets that cannot pay modeled round-trip costs. Replays have separate budgets and may be processed in a different order from a live session. No broker orders.

The historical 91-minute matched comparison remains a separate benchmark with independent symbol sizing and its original cost and timing assumptions.

## Build 15 · adaptive research only

Run python3 adaptive.py on the three previously studied splits (September 2025 through May 2026). Each arm gets the same mornings with 91 consecutive minutes. First matching setup at 10:00, 10:15 or 10:30 ET consumes the day even if a short is blocked. Reference range is the first 15 minutes of the study window, including for BTC. QQQ prefers breakout retests then volume momentum, SPY failed sweeps then rotation toward VWAP, BTC retests then sweeps. Reversion targets use the signal-time VWAP distance from the next fill. Compare individual families, combined rules, double costs, delayed fills and hypothetical shorts independently. No borrow costs modeled. Missing metric keys mean no observations. All exploratory, none approved. Shadow console prints an additional comparison, chart retains Build 14.

QQQ diagnosis on consumed June–August data: 63 complete opening windows, 20 price confirmations, 3 with rising volume, 2 of those missing the full exit horizon. One simulation.

## Build 14 · observational mode only

After noon ET set local APCA_PAPER_KEY and APCA_PAPER_SECRET, run python3 shadow.py --capture YYYY-MM-DD once per session. GET only. Reports current account block flag, open QQQ order count and position presence on new capture. Local Alpaca IEX bars persist under data/shadow. Run python3 shadow.py to rebuild reports/LiquidityBot-Shadow.html offline. Export notes separately. Missing minutes truncate replay. No scheduler, submissions or fill tracking. December 14–22 yielded seven passes. June 26 is a selected historical signal for comparison only.

## Build 13 · QQQ remains observational

June–August 2026 consumed. 64 IEX mornings, 47 complete through 11:59, 61 control trades. One qualifying simulated trade (+1.03R), zero without that winner. No recalibration. Reproduce with python3 holdout.py from data/holdout/YYYY-MM-DD.csv (raw Alpaca IEX 09:30–11:59 ET, symbol,Unix seconds,OHLC,volume,VWAP, LF without trailing newline).

## Build 12 · paired exits

Run python3 exits.py. All 105 original trades reconciled. Compare half duration, a 1R target and a trailing stop one initial R below the best completed high, active next bar. MFE and MAE use conservative bounds on triggered exit candles. SPY trailing improved from -4.43R to +1.01R in sample. QQQ retained its original exit and BTC remained negative. No rule change.

Build 13 protocol before opening new data: only the Build 11 screen survivor QQQ, original 10:00 continuation, 30 minutes, 2R, no changes. Evaluate June through August 2026 IEX mornings once against the same-clock control. Require at least 15 trades, positive net after doubling costs and a separate one-minute delay, positive complete-session net, positive net excluding the largest winner, and higher mean net R than control. Failure keeps it observational. No automatic promotion or broker authorization.

## Visual review · historical only

Run `python3 visual.py` with verified local data. Open reports/LiquidityBot-Replay.html locally to inspect 105 Build 11 independent simulations. Notes are browser-local. Export JSON to preserve observations for later review. Never commit generated pages, trade logs or private observations. No broker connection or automatic learning.

## SpaceX pilot · 2026-12-21

SPCX joins the research watchlist separately. The IEX sample contains 11,549 of 11,550 expected minutes over 77 mornings from September 1 through December 18. Only 76 complete mornings qualify. Core studies and reserved dates remain unchanged. No trading eligibility.

## Build 11 · decision

No setup advances to paper trading or reserved data. The inspected September 2025 through May 2026 sample is exploratory. The protocol was committed before the comparison. Each row is independent and long only. All return columns show net R summed across simulated trades.

| Setup | Trades | Base | Double costs | Delay 1 minute | Complete mornings | Mar–May |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| QQQ volume-confirmed continuation | 41 | +4.95 | +1.99 | +7.00 | +1.24 | -3.24 |
| SPY failed breakdown | 34 | -4.43 | -9.00 | +0.77 | -3.81 | +4.04 |
| BTC expansion | 30 | -7.82 | -14.52 | -6.65 | -7.82 | -1.28 |

- QQQ passed the initial screen. Mean net R was +0.121 versus -0.088 across 181 control trades. The paired interval includes zero. Of 41 exits, 35 were timeouts and six were stops. No trade reached the gross 2R target. Returns depended on partial mornings and deteriorated in the latest period.
- SPY earned just +0.14R before costs. BTC lost 1.11R before costs despite its wider stop and longer hold. Both failed the screen.
- All 41 QQQ trades matched IEX quotes. Four entry snapshots exceeded 100 bps full spread. Including them gives -32.38R in the half-spread scenario. Omitting them gives +2.28R across 37 trades, including -4.33R in March–May. These are single-venue sensitivities, not executable return estimates. All four exploratory spread cuts lost in March–May.

Next, obtain comparable consolidated quotes for QQQ or specify an independently justified cost model before proposing a new test. Do not optimize against anomalous snapshots. June–August 2026 remains untouched. No active orders, deployment or eligibility decision follows from the screen.

## Build 10 · offline research readiness

The QQQ, SPY and BTC lab is ready for strategy research on the inspected morning data. In a clean copy all 196 lab inputs restored from the authorized cache and produced a byte-identical control ledger. The full local suite passed 79 tests. Without private data 74 passed and five skipped. Direct Binance download matched a pinned monthly archive. The key-based Alpaca fetch remains unverified against a live account.

Next work is to specify a hypothesis, choose a benchmark, state rejection criteria before testing and record every attempted rule. The calendar periods used so far are exploratory. Keep June–August 2026 untouched. Quote coverage remains partial and exact fills are unknown. No paper or live deployment is authorized by a successful test.

## Build 9 · experiment runner

A fixed-time engineering control replayed 273 calendar days under four scenarios with identical output on repeat. All 12 accounts reconciled. These checks exercise software only. No new validation dates were read.

## Build 8 · portfolio engine

The new engine separates signal decisions from entries, exits and shared account limits. It runs offline and leaves prior study results intact. No strategy was selected or deployed.

## Active research · Build 7

Research only. All 63 tests passed locally. Coverage now spans September 2025 through May 2026. The previously selected filters lost 5.13R on QQQ, 24.59R on SPY and 0.46R on BTC in the earlier September–November sample with Build 6 cost assumptions. That historical extension is not a forward test.

| Symbol | Complete mornings | Missing minutes | Additional usable setups |
| --- | ---: | ---: | ---: |
| QQQ | 134/187 | 111 | 19 |
| SPY | 175/187 | 19 | 7 |
| BTC | 273/273 | 0 | 0 |

March–May comparison on the original ETF trades only. All 65 trades had usable quote pairs. Entries and scheduled exits use minute boundaries. Stops and targets use the first matching print in the exit minute. IEX spread estimates are single-venue sensitivity checks, with no guarantee of fills.

| Symbol | Trades | Original net R | Half-spread per leg | Plus 0.5 bp per leg |
| --- | ---: | ---: | ---: | ---: |
| QQQ | 24 | +1.34 | +0.75 | -0.32 |
| SPY | 41 | +3.18 | -0.27 | -3.76 |

Six additional March–May QQQ observations returned +4.45R and two additional SPY observations returned -1.84R using half-spreads. Keep these separate. Full-session selection affects the findings. BTC requires matched Binance BTCUSDT quotes. No setup qualifies for promotion. Keep June–August 2026 untouched until data rules and cost assumptions are fixed.

## Prior research · Build 6

Restrict new studies to QQQ, SPY and BTC. No paper execution. All 56 local tests passed. Development covers December 2025 through February 2026. Validation covers March through May 2026. All 1,181 first-signal decisions reproduced using prefixes ending at their confirmation. The complete validation ledger reproduced byte for byte.

| Instrument and filter | Complete mornings, early / later | Early net R | Later trades | Later net R | One minute later | Twice the modeled costs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| QQQ trending VWAP reversal | 51 / 52 | +2.21 | 24 | +1.34 | +9.19 | -0.80 |
| SPY mixed breakout | 57 / 61 | +15.41 | 41 | +3.18 | -1.91 | -3.79 |
| BTC cost-screened VWAP reversal | 90 / 92 | +1.81 | 8 | -4.83 | -4.68 | -6.39 |

All nine unfiltered instrument-method combinations lost after modeled costs in validation. QQQ turned negative after removing its best trade. SPY was sensitive to latency. BTC had only eight filtered observations. Treat these as research leads. Next, compare ETF fills against timestamped quotes and reserve a new period before changing rules. No symbol expansion until evidence supports it.

## Prior experiments · Build 5

Python 3.12 manual validation. All 50 tests passed with local archives present. Across BTCUSDT, TAOUSDT and ZECUSDT, 36 spot archives passed provider checksums, pinned replay and full minute coverage. These are four UTC batches selected for timestamp and daylight-saving regression tests.

| Inclusive UTC dates | Bars | Session-side events |
| --- | ---: | ---: |
| 2024-12-31 to 2025-01-01 | 8,640 | 12 |
| 2025-01-02 to 2025-01-05 | 17,280 | 24 |
| 2025-03-08 to 2025-03-10 | 12,960 | 16 |
| 2025-11-01 to 2025-11-03 | 12,960 | 18 |

Run python3 replay.py to repeat. One bar may trigger multiple events. No trades, performance estimates or continuous history implied.

## Post-sweep checks

With the README example, 70 session-side events across 51,840 bars yielded 68 grouped sweep times per method. All 25 confirmation histories reproduced with candles cut off at confirmation. There were 23 distinct symbol-minute combinations. The sample is unsuitable for estimating a trading edge.

| Method | Confirmed | Expired | Invalidated | Mitigated |
| --- | ---: | ---: | ---: | ---: |
| FVG | 17 | 18 | 22 | 11 |
| IFVG | 8 | 37 | 13 | 10 |

## Build 4 review and offline execution

The previous sample report reproduced byte for byte after fixing two edge cases. Unfinished windows remain pending and an opposite repeat sweep can disqualify a fresh sweep on the same bar.

The simulator used the README examples. The extension adds 21 daily archives (30,240 minutes) across the same three pairs. Fresh extension downloads matched the local ledger byte for byte. Across both batches, 8 of 22 entries were hypothetical shorts. Results are descriptive and include overlapping exposure across symbols.

| Batch | Confirmations | Trades | Gross R | Net at 3 bps/side | Net at 7 bps/side | Net at 12 bps/side |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 25 | 15 | -0.041 | -3.165 | -7.330 | -12.536 |
| Nov 4–10 | 13 | 7 | +2.347 | +0.732 | -1.420 | -4.111 |

These short samples serve regression testing. The second batch is adjacent to previous observations and has already been inspected. Reserve untouched data for evaluation. No demonstrated edge.

## Build 5 comparison

Build 4 replay matched both prior ledgers before changes. Moving consumed-sweep checks ahead of directional conflicts preserved all 22 trades. The two November 4 rejections are now classified as overlaps. No change to the original fees or targets.

Nine additional monthly archives contributed 388,800 bars across the same three spot pairs. Both inspected periods use the README example. Each cell lists simulated trade count and total net R at 7 bps per side. Each scenario runs separately.

| Scenario | Dec 2025 – Jan 2026 | Feb 2026 |
| --- | ---: | ---: |
| Baseline | 82 / -77.03 | 40 / -35.14 |
| One-minute delay | 78 / -68.30 | 36 / -34.72 |
| Planned costs capped at 0.25R | 27 / -9.21 | 19 / -1.73 |
| Cost screen plus delay | 27 / -13.27 | 18 / +2.89 |
| FVG alone | 57 / -51.25 | 22 / -9.40 |
| IFVG alone | 33 / -36.96 | 23 / -27.59 |

The baseline lost 13.06R and 10.07R before costs. Of its 122 trades, 121 had controls. Matched trades lost 110.79R after costs versus 96.75R for the controls. The cost screen cut trade count and did not establish positive expectancy. Keep all variants experimental. The fixed 10,000-unit sizing example produced baseline changes of -428.26 and -137.26 quote units. These are hypothetical scenarios.

A read-only IEX one-minute check for SPY, QQQ and NVDA on February 10, 2026 from 01:00 to 16:59 UTC returned no bars before 13:00 UTC for any symbol. That sample cannot establish the requested overnight levels. No equity data was imported.

## Source review

- [Binance](https://github.com/binance/binance-public-data) documents the timestamp switch and checksum convention. Verified scope is limited to the samples above.
- [FDS](https://github.com/Aryan092/fds-indx-data) lists ETF bars derived from WRDS TAQ. Check usage rights, adjustment basis and session boundaries before ingesting.
- [Quant Research](https://huggingface.co/datasets/Liangzhi-Li/quant-papers-vs-baselines-data) is a mixed project archive with an other license label. Equity coverage and usage rights remain unverified. Avoid executing archived scripts.
- [CryptoCoin](https://huggingface.co/datasets/linxy/CryptoCoin) lists the three pairs. Compare overlapping timestamps and values with the original source before treating it as corroboration.

