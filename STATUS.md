# Research status · 2026-12-20

Python 3.12 manual validation. All 41 tests passed with local archives present. Across BTCUSDT, TAOUSDT and ZECUSDT, 36 spot archives passed provider checksums, pinned replay and full minute coverage. These are four UTC batches selected for timestamp and daylight-saving regression tests.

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

## Source review

- [Binance](https://github.com/binance/binance-public-data) documents the timestamp switch and checksum convention. Verified scope is limited to the samples above.
- [FDS](https://github.com/Aryan092/fds-indx-data) lists ETF bars derived from WRDS TAQ. Check usage rights, adjustment basis and session boundaries before ingesting.
- [Quant Research](https://huggingface.co/datasets/Liangzhi-Li/quant-papers-vs-baselines-data) is a mixed project archive with an other license label. Equity coverage and usage rights remain unverified. Avoid executing archived scripts.
- [CryptoCoin](https://huggingface.co/datasets/linxy/CryptoCoin) lists the three pairs. Compare overlapping timestamps and values with the original source before treating it as corroboration.

## Next milestones

1. Check equity permissions, session calendars and timestamp semantics before importing equity data.
2. Benchmark against matched non-sweep windows. Measure the effect of delayed entries and actual bid/ask costs.
3. Freeze rules before chronological holdouts. Keep simulation offline.

No deployment or scheduled reports are configured by this build.
