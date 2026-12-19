# Research status · 2026-12-19

Python 3.12 manual validation. All 16 offline tests passed. Across BTCUSDT, TAOUSDT and ZECUSDT, 24 spot archives passed provider checksums, pinned replay and full minute coverage. These are three separate UTC intervals selected for timestamp and daylight-saving regression tests.

| Inclusive UTC dates | Bars | Session-side events |
| --- | ---: | ---: |
| 2024-12-31 to 2025-01-01 | 8,640 | 12 |
| 2025-03-08 to 2025-03-10 | 12,960 | 16 |
| 2025-11-01 to 2025-11-03 | 12,960 | 18 |

Run python3 replay.py to repeat. One bar may trigger multiple events. No trades, performance estimates or continuous history implied.

## Source review

- [Binance](https://github.com/binance/binance-public-data) documents the timestamp switch and checksum convention. Verified scope is limited to the samples above.
- [FDS](https://github.com/Aryan092/fds-indx-data) lists ETF bars derived from WRDS TAQ. Check usage rights, adjustment basis and session boundaries before ingesting.
- [Quant Research](https://huggingface.co/datasets/Liangzhi-Li/quant-papers-vs-baselines-data) is a mixed project archive with an other license label. Equity coverage and usage rights remain unverified. Avoid executing archived scripts.
- [CryptoCoin](https://huggingface.co/datasets/linxy/CryptoCoin) lists the three pairs. Compare overlapping timestamps and values with the original source before treating it as corroboration.

## Next milestones

1. Check equity permissions, session calendars and timestamp semantics before importing equity data.
2. Define post-sweep FVG and IFVG ordering, expiry and mitigation. Reject same-bar ambiguity and test prefix stability.
3. Freeze rules before chronological holdouts. Include spread, fees, slippage and conservative same-bar fills. Keep simulation offline.

No deployment or scheduled reports are configured by this build.
