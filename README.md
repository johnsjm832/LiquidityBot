# LiquidityBot

Research only. Audit Binance spot one-minute bars before studying intraday patterns. No account, API key, order routing or external Python packages required.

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
