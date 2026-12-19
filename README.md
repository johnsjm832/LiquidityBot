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

Use Python 3.11+ with system IANA timezone data. Run `python3 replay.py` for the pinned regression samples. It uses curl to download 24 daily archives and their checksums to temporary storage. A provider revision fails the replay. Investigate changes before updating sample_pins.json.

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
