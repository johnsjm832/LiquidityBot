# Research status · 2026-12-19

Manual validation on Python 3.12. Eight offline tests passed. Six spot archives passed for BTCUSDT, TAOUSDT and ZECUSDT on 2024-12-31 and 2025-01-01 UTC. Each had 1,440 complete minutes. Run sh smoke.sh to reproduce and record current digests. Archives can be revised. This sample tests the change in timestamp units only. No returns, fill quality or trading readiness established.

## Source review

- [Binance](https://github.com/binance/binance-public-data) documents the timestamp switch and checksum convention. Only the six files above have passed.
- [FDS](https://github.com/Aryan092/fds-indx-data) lists ETF bars derived from WRDS TAQ. Check usage rights, adjustment basis and session boundaries before ingesting.
- [Quant Research](https://huggingface.co/datasets/Liangzhi-Li/quant-papers-vs-baselines-data) is a mixed project archive with an other license label. Equity coverage and usage rights remain unverified. Avoid executing archived scripts.
- [CryptoCoin](https://huggingface.co/datasets/linxy/CryptoCoin) lists the three pairs. Compare overlapping timestamps and values with the original source before treating it as corroboration.

## Next milestones

1. Build a multi-day coverage manifest. Pin digests, reject duplicate dates and expose missing sessions. Check equity permissions separately.
2. Add New York session windows and daylight-saving regression cases. Test sweep ordering and gap mitigation without future bars.
3. Freeze rules before chronological holdouts. Include spread, fees, slippage and conservative same-bar fills. Keep simulation offline.

No deployment or scheduled reports are configured by this build.
