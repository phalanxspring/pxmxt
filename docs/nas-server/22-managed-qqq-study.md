# Managed QQQ paper comparisons

## L.1121–1150 · Portfolios, execution and lifecycle

This companion to the fixed-horizon study uses its own local qqq-managed-v1.sqlite ledger. The original automatic QQQ and NDX portfolios, manual records and fixed-horizon results remain separate. Only QQQ 0DTE strategies with complete primary, control and directional challenger verdicts and qualifying flow context enter the new comparison. Primary here is a synchronized replica. It waits for the same information cutoff as the two other study portfolios. The operational paper portfolio can act earlier. Nothing in the study can submit an order.

Start all three at the last completed verdict within the original five-minute slot. Reject signals older than 15 seconds even when inference caused the delay. Each arm has its own single-unit position limit per strategy. An occupied arm is busy, distinct from a skip. Admit at most ten distinct study contracts in total, reserving 22 for the original automatic portfolios. Reuse the same socket and fallback batch of up to 32. No additional data source or account access. The existing pause flags and execution lock apply.

The same code handles entry repricing, displayed size, modeled impact, commission, stop, target and session-end triggers for all portfolios. Require post-trigger observations as in document 20. Missing exits remain unresolved. The comparison models independent hypothetical fills without competing for the displayed size. There is no roll, overnight holding or broker routing in this 0DTE study.

## L.1151–1170 · Confidence and profitability

Show closed net results, win rate including flats, average trade, gross winning net dollars divided by absolute losing net dollars, last 20 observed dates, daily peak-to-trough dollar drawdown and unannualized daily mean divided by sample standard deviation. The rolling column uses dates with at least one skip or close within the selected period. Missing denominators remain unavailable. Open, busy, expired, capacity-limited and unresolved cases are counted separately.

For paired inference require a closed trade in at least one arm and only closes or explicit skips in all three. Sum these differences within trading date before estimating daily means. All-skip cases supply no comparative evidence. Report two-sided Student intervals using 5% divided across three pairwise comparisons. Estimated independent days for a $5 mean daily difference use observed daily standard deviation, a 2.394 critical normal value and 0.842 for 80% planning power. No variance estimate means no interval or planning count. These provisional estimates assume independent sessions and do not control repeated looks, strategy searches or selection bias. They cannot prove profitability.

## L.1171–1210 · Regimes, weighting and memory

Classify QQQ versus the previous session close with the existing flat, up, strong up, down and strong down bands. Use unknown when the close is absent. Retrieve up to 40 earlier closed outcomes per managed portfolio (Primary, Control and Challenger) in the same strategy, regime, session third, modeled probability decile and $100 modeled risk band. Require five closes over at least three previous dates independently per portfolio. Only profit target, protective stop and session close outcomes with finite net amounts qualify. Missing arms remain unknown. Count overlapping slots once across the eligible portfolios. Reports by arm are selected samples, not independent votes or a paired estimate of superiority.

Provide the same matched_prior context to all three Qwen 14B paper reviews. Supply it to fresh paired-owner QQQ Discovery comparisons for single-unit same-day candidates during regular hours, linked to exact ranks. Show qualifying portfolio stats in the Calculations inspector. Use mean net, win and loss counts and worst result as advisory evidence for close rankings and include/skip decisions. No direct adjustment to modeled POP, EV, costs, protective exits or risk gates. Store matched aggregates with the candidate. No on-device retraining or account details. No propagation of shadow weights to Discovery or orders.

## L.1211–1240 · Counterfactuals and walk-forward evaluation

When one portfolio explicitly skips a candidate closed by another, count that synchronized result once as missed profit or avoided loss. Never apply this to realized totals. This is an opportunity-level proxy and ignores downstream portfolio occupancy.

Within each strategy and overall, train on up to 60 preceding paired days. Begin with equal weights. After 20 prior days, form strengths of one plus daily mean divided by the greater of $5 and sample daily standard deviation, clipping the adjustment to ±0.5. Normalize to positive weights. Compare the next day's weighted simulation with an equal blend, then advance one date. This is a research blend of paper returns, without fractional order execution. The after-hours worker persists a daily evaluation over up to 120 recorded dates. It retries missing dates and defers unresolved processing while open positions or signals remain active.

Use adaptive weights in the saved shadow result only once there are at least 60 paired days, the lower bound of the forward excess mean exceeds zero and the last 20 forward differences sum positive. Otherwise use equal weights again. Candidate weights remain inspectable in the local evaluation record. The thresholds are provisional. The blend can beat the baseline and still lose money. Future validation must examine coverage, model latency, opportunity selection and losses before any broader use.

## L.1241–1250 · Dashboard

Paper orders → QQQ · Primary vs control vs challenger → Managed QQQ portfolios. Use the existing date range and the managed strategy selector. The managed graph and statistics use observed outcomes by portfolio. Matched comparisons have their own denominator. The latest frozen study on or before the end date can use dates preceding the selected range. It is labeled separately. The owner-only, no-store range endpoint returns aggregates only. Never pool results from this panel with other simulations.

## QQQ integration status

Open Paper orders → QQQ · Qwen integration status. The panel refreshes once per minute while open, separately from the selected comparison period. The paired-owner GET /dashboard/paper-session?integration=true is read-only and uncached. Before the exchange closes it reports eligibility for that session. After close and on nontrading days it uses the next exchange session.

Readiness uses the same rolling query as Qwen. Count up to 40 finite closed outcomes separately per portfolio, strategy, regime, session third, modeled POP decile and $100 risk band. Unknown regimes cannot qualify. Show the group with the fewest additional trades needed, then fewest sessions and most completed trades. Expand all groups to see the others. The remaining trade count assumes matching closes distributed optimally across new trading dates, allowing for older dates rolling off. Trade and session requirements overlap. No history starts at five trades across three dates. Qualification of one group does not qualify unrelated candidates.

The two cells per portfolio distinguish history collection, eligibility awaiting a model response, and observed response. Keep at most six most recent timestamps in memory_receipts inside the isolated managed ledger. Discovery counts a successful Qwen review with matched_prior. Paper counts a valid include or skip decision for a strategy with matched_prior in the operational QQQ paper review. Neither requires execution. Timestamps refer to any eligible group for that portfolio since tracking began. They establish delivery and a response, not a causal ranking change. Absence of a receipt is not proof of model failure.
