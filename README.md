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
