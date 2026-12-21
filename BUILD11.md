# Build 11 research protocol · 2026-12-21

Freeze before computing these outcomes. This is an exploratory test on previously inspected mornings. No reading June–August 2026, parameter search, borrowing, orders or automation. Every planned setup appears in the results, including failures.

## One decision per instrument

At 10:00 New York time use only 09:30–09:59 closed bars. BTC uses the same reference clock every day. Long only. Use the next open and the existing portfolio engine with a 2R gross target. The stop distance is half the first 30-minute range, with a 0.6% floor on the 09:59 close for BTC. Hold ETFs up to 30 minutes and BTC up to 60. Skip zero ranges.

- QQQ continuation. Close above the first open and session VWAP, in the top third of the 30-minute range. Require strictly greater total volume in minutes 26–30 than in 21–25.
- SPY failed breakdown. The second 15 minutes must trade strictly below the first 15-minute low. Require a final close strictly inside the first range. Tag compression when the first range is narrower than the second.
- BTC expansion. Require a strictly wider second 15-minute range and a final close above the first 15-minute high. The longer hold and stop floor test whether the cost problem persists on a wider price scale.

## Benchmarks and rejection

Compare each instrument independently to cash and an unconditional long at the same clock time with identical exits, costs, sizing limits and data rules. Compare mean net R per trade to the eligible control and report the unselected days separately. One R is price distance times simulated units, excluding costs. Reconcile every selected day to the corresponding control in R. Inspect the combined portfolio separately, with simultaneous capital constraints. Use the existing three splits, account resets and four scenarios. Costs are 1 bp per ETF side and 7 bps per BTC side in the base case. Measure delay and cost stresses separately. Prefix-only data must be contiguous through the entire possible holding period.

A setup can advance to a fresh test only if all conditions hold:

1. At least 30 base fills across all three splits and at least five per split.
2. Positive pooled base net R and positive net R in at least two splits.
3. Positive pooled net R with doubled costs, one-minute delay and complete mornings only, separately.
4. Positive pooled base net R after removing the best trade and higher base mean net R than the unconditional control.

Report every failed condition. These are engineering screens, not statistical proof. Use a descriptive five-calendar-day block bootstrap, preserving non-trade days and period boundaries, for uncertainty about the base mean advantage. No validation release or automatic promotion. Diagnose gross direction, costs, context, outcome concentration and missing data before proposing another test.
