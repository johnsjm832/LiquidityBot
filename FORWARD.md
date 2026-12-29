# Forward experiments · 21–25

Paper only. Start each cohort on its first deployment. No historical fills, automatic promotion or order routing. Preserve 18–20. Keep the same 10 bp per side, ask entry, bid exit, 5 s decision and 15 s entry deadlines. Each new portfolio has its own $10,000 reference capital, two slots, $5,000 exposure cap, $2,500 position cap, $25 planned trade risk and $100 daily risk. Stop gaps may exceed plan. Select the portfolio on the authenticated chart. A separate worker records actual decision times, so contemporaneous fills can differ. Unfilled decisions expire from storage after seven days.

## 21 · Range screen

Repeat 20 with one extra eligibility test at the first valid quote. Require one mean range of the six signal bars to exceed fees at entry and entry plus one range, the full current spread, and 1 bp of entry for execution uncertainty. This is a volatility proxy, not a predicted return. The reserve and spread enter eligibility only. Realized P&L already incorporates the bid and ask. Compare with 20 on common dates including skipped opportunities.

## 22 · Regime selection

Keep 21's screen, sizing and exits. Use each asset's and BTC's existing one-hour trend classification on completed quarter hours. Reject falling markets. Breakouts and retests require both trends up. A five-minute sweep requires a local range with greater mean candle width over the latest four quarters than the preceding two, with nonzero prior width. Preserve clock priority. A rejected setup cannot fall through to a faster one. Compare against 21. This tests a fixed hypothesis, without adapting thresholds to results.

## 23 · Separate breakout portfolios

All three run Build 21's cost test and BTC downtrend veto. Compare a 15-minute breakout alone (23raw), the same rule with both rolling one-hour trends up (23), and an independent hourly breakout (23hour). Each requires six complete UTC-aligned bars of positive-volume minutes. The final close must exceed all five prior highs and final volume must exceed their mean. Confirmation uses four completed 15-minute bars ending at the decision, including the signal. Both distant and recent missing minutes block hourly signals. Each portfolio uses a two-hour maximum hold with the same 2R target and fee-floor stop as 20. These are forward hypotheses. Previously explored dates cannot validate them.

## 24 · Same-entry exit study

Eligible fills from 21–23 create six independent observations, never additional portfolio positions. Evaluate every arm on later observed bids in receipt order with increasing Coinbase sequence numbers (25.1 onward), an initial protective stop, and the same size, spread treatment and fees. Each fixed horizon (1, 2 or 4 hours) keeps only that stop. Compare those three with one another to isolate duration. The other arms keep the original deadline. Trail replaces the fee floor with a one-range trailing distance after 1R. Volatility replaces the target with 1.5 times the six-bar mean 15-minute range above entry, floored at break-even. Structure raises the initial stop to the last closed 15-minute low if between the original stop and entry bid. Volatility and structure retain the original fee-floor rule. Stop takes precedence over target, then timeout.

Actual and alternative positions persist independently across restarts. Each comparison includes only completed pairs with no flagged quote gap on either path. Report pending and excluded pairs. Alternative outcomes overlap and do not model subsequent portfolio constraints. New fills from 20 onward also track best and worst observed bid movement in USD from entry ask, before fees, including zero as the starting point and the entry spread as adverse. No historical extrapolation. The fast buffer holds 120 seconds, then recovery uses sampled quotes, so unobserved extremes remain possible.

## 25 · Forward evaluation

The first full minute after installation starts a shared forward cohort. Portfolio comparisons use entries signaled within the latest 28 days, capped at the cohort start. Report open counts separately. Closed net includes flagged gaps. Gross already includes spread and subtracting fees once gives net. Expectancy is mean closed net USD, profit factor is gains divided by absolute losses (undefined without losses), and drawdown uses realized cumulative net ordered by exit. Compare the latest 14 days with the preceding 14 days by signal time. Empty or partial periods have no validation status. The 24-hour decision counts include skips. The separate all-time journal retains its original scope.

Freeze one reference mark per asset and minute after the 15-second entry deadline. Use the first observed fresh bid/ask with both clocks after second 5 and receipt by second 15, with BTC context from that minute's Build 20 decision when available. Never use a later repair to infer a missing mark. Passive is an equal-weight purchase at each ask on the first common mark and liquidation at each bid on the last. No rebalancing.

For each filled entry minute, compare a fixed two-hour return to 1,000 seeded draws with replacement from available earlier days within the window, matched on asset, UTC minute and BTC regime. Both use the same mark convention and 0.10% per side. No portfolio sizing, path stops or intra-window gap checks in this endpoint-only diagnostic. A gap-flagged portfolio entry can still have valid marks. Expose unready horizons, missing endpoints and absent prior matches separately. Draws do not increase independent sample size. Overlapping outcomes, thin histories and market selection preclude a significance claim. No rule changes automatically.

Review net expectancy, realized drawdown, coverage, doubled costs, the randomized comparison and forward stability together. Retain the control unless a challenger demonstrates a positive result after costs over fresh observations. Keep raw data and the SQLite volume private.

### Quote audit · 25.1

Use a selected paper trade from Builds 20–23 and its signal bar epoch on the authenticated dashboard. For example, request `/paper?build=20&pair=BTC-USD&bar=SIGNAL_EPOCH&verify=1`. This read-only check reconstructs a closed trade from the retained quote sequence, using its recorded distance, duration and units. It independently calculates the initial stop, 2R target, fee floor, first exit, costs, net, spread and bid excursions. It compares an ordered digest and count against the observations processed by the simulator.

| Result | Meaning |
| --- | --- |
| verified | The accepted quote path and execution checks agree. Read the gap flag separately. |
| incomplete | Some evidence is unavailable. The most recent slice may still be pending. |
| mismatch | The path or at least one calculation disagrees. Investigate before using the result. |
| legacy | This entry predates sequence evidence or lacks an entry sequence. |
| open | No final exit is available yet. |

For raw evidence replace `verify=1` with `tape=1`. Pass the returned `after` cursor unchanged until null. The fifth column is the exchange sequence, null for older quotes. Tied receipts can span pages. A raw page can include other quotes at the same boundary. Start at the entry sequence and stop at the recorded final sequence. Ignore repeated or decreasing sequences. Legacy rows without sequence evidence cannot establish exact event order.

Receipt minus exchange time must fall between −2 and 5 seconds inclusive. Entry still requires both clocks after the decision and neither more than five seconds old at processing. Increasing sequence numbers identify subsequent observations even if exchange timestamps tie or regress. Build 24 shares these rules. Benchmark marks use the same receipt lag bounds and preserve their original sampling window.

The worker copies overlapping 90-second slices once per minute after the deadlines. The shared limit remains seven days or 500,000 rows. The archive cannot drive fills. Verification covers the simulator's accepted observations only. It cannot prove that every market event arrived, establish order book depth, or validate the original signal. Keep earlier execution cohorts separate. Skipped-window logs distinguish elapsed time at worker start, database lock wait and final decision delay.
