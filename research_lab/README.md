# Isolated signal comparison

## Experiment 1 · Range expansion

Exploratory only. Reuse the already inspected Coinbase USD sample, 24 November through 23 December 2026 UTC. Measure raw setup events. The data cannot reproduce minute confirmations, live portfolio constraints, observed quotes or Build 20's entry clock. A separate untouched sample is required for any validation.

- Evaluate each market independently. Use the first matching rule from BTC sweep then retest, ETH retest, SOL momentum, TAO reclaim, and ZEC sweep then momentum. ZEC remains control only.
- The challenger accepts an existing event only when the trigger candle's high minus low exceeds the mean of the preceding five ranges. This tests whether unusually wide trigger bars justify trading costs. Do not tune thresholds or select by the second period.
- Use six complete quarter hours, next open entry and exit four bars later. Repeat with both prices delayed one bar. Require complete coverage through the delayed exit, independently within each side of the 14 December split. Count excluded windows. Space baseline entries by at least four bars. A rejected event leaves the slot idle for both entry clocks.
- Report average basis points per baseline opportunity after illustrative round-trip costs of 20 and 40 bp, and delayed 20 bp. A rejection scores zero. Show counts and days separately, with null estimates for no baseline. Positive improvement alone does not demonstrate positive expectancy. No automatic promotion.

## Reproduce and review

1. From the repository root use `python3 -B -m unittest -v research_lab.test_compare` for synthetic fixtures. For the local archive use `python3 -B -m research_lab.compare --data data/build17`. All five CSVs must match the frozen checksums. Run `python3 -B -m unittest -v` for regressions, including the optional comparison against results.json when the private TAO file is present.
2. Keep future hypotheses and their outputs separate. Review input boundaries, costs, absence of writes and isolation, then independently rerun the comparison and check the complete diff and regressions before committing.
3. Use Railway create-sandbox with just the repository, environment and reviewed commit. Omit services, deployments, public URLs and secrets. Allow three minutes until sleep and 15 until idle deletion. The replay worker runs synthetic tests only, then waits for a fork. Check its commit and logs, fork the running sandbox, and verify the fork independently. A failed test must exit the worker. Never apply the sandbox file to a Railway environment.
4. Verify the exact tested files on GitHub and merge only the reviewed SHA. The production service should watch all paths except `/research_lab/**`, `/.railway/**` and `/AGENTS.md`. Check that a lab-only merge leaves the running deployment ID unchanged.

## Outcome

At 20 bp the filter stayed negative for BTC, ETH and SOL in both periods. It improved the earlier ETH and SOL comparisons but worsened both in the later period. TAO improved from −40.82 to −18.51 bp per opportunity in the first period and from +6.57 to +13.17 in the second, where just 12 events passed the filter. No candidate showed positive results across both periods. No changes to active rules.

### Precision check

The original baseline called the float-based `flex.reclaim` to preserve comparability with the paper experiment. A separate decimal calculation found one additional TAO bounce exactly at the threshold on 30 November at 08:15 UTC. The float calculation put the threshold just above the observed high. With exact decimal comparisons there were 50 baseline and 24 accepted events in the first period, yielding −41.78 and −19.92 bp per opportunity at 20 bp cost. The later period was unchanged. This sensitivity does not change the conclusion. New replays use the corrected `reclaim-decimal-1` comparisons. The regression uses tao_decimal_first.json for that one period and results.json for all other comparisons. The original result file stays frozen.
