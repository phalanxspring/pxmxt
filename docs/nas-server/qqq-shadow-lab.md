# L.361–580 · QQQ shadow research

This release starts the following workstreams. Number ranges describe scope. They do not imply 220 independent models or completed validation. Low maintenance remains the default. No execution permission, new remote feed, credential, account access, ranking weight or production schema migration is added.

| Range | Implemented or reused | Limits |
|---|---|---|
| 361–370 | Compare Decision Desk, entry, exit, futures and historical studies with the new independent replay | Existing ranks remain the control |
| 371–385 | EWMA of remaining five-minute squared log returns blended equally with 30 matched sessions. Compare with nearest candidate leg IV squared times years | Variance gap proxy, no tradable volatility premium inferred |
| 386–400 | Retain Merton, Bates and Heston scenarios. Add jump incidence and exact worst-decile expiration loss on matches | Five-minute bars miss intrabar jumps. Extreme value fitting deferred |
| 401–415 | Reuse timestamp-checked futures returns, volume pace and signed-flow checks. Display synchronized five-minute /NQ minus /ES | No signed tape reconstruction, Hawkes estimation or cash-index basis |
| 416–430 | Deduplicate candidate contracts and weight by unsigned gamma × open interest × spot squared for 100-share contracts and a 1% move | Limited strike universe. Dealer sign and flip unknown |
| 431–445 | Opposing excursion ≥0.5% from anchor spot using subsequent lows or highs, plus closing sign flip against previous close | Flat initial move has no reversal. Touch is a monitoring proxy |
| 446–460 | Thirty nearest same-clock moves from previous close, ten baseline pseudo-observations, range flag. Existing HMM remains separate | Outside-range cases wait |
| 461–475 | Short-strike touch and conditional profitable finish supplement exit retention study | No guaranteed intervention or fill |
| 476–490 | Penalized logistic forecast using signed and absolute move, trailing ten comparable days of remaining realized RMS and interaction | Experimental comparison only. No boosted ensemble yet |
| 491–505 | Walk-forward Brier, reliability bins, recent drift, rolling absolute residual band for close | Coverage is empirical. No independence or formal coverage guarantee |
| 506–520 | Compact risk checks for Qwen analyst and skeptic if within payload limit. Separate aggregate calibration and objection labels via history_review | Review remains queued during outage. No private holdings sent |
| 521–535 | Incremental portfolio expected shortfall divided by candidate risk when current exposure exists. Mean expiration P/L per risk for matches | No sizing changes |
| 536–550 | Wait reasons combine desk failures, range, net economics, touch, width and validation | Shadow only. Weak if neighbor Brier fails baseline or coverage below 85% |
| 551–565 | Compare first eligible same-day desk row with same trade after abstentions, up to 240 half-hour records. Use settled closes and zero for skips | Overlapping simulations, no performance credit or inferred historical fills |
| 566–580 | Historical Replay shows clock validation and Qwen audit. Decision Desk shows latest dated review and settled comparison | Research screens only |

## Timing and accounting

The opt-in worker reads the existing nine-month QQQ archive after hours. Local qqq-lab-v1.sqlite holds one aggregate audit per as-of date and only the latest match profiles. The four clocks are 10:30, noon, 14:00 and 15:00 Eastern. Require a regular 78-bar grid, preceding session close and 40 earlier observations plus 30 calibration errors. Predictions use the completed prefix only. Labels use later bars and the daily close. The close band uses up to 60 prior absolute errors. Each test date can contribute at all four clocks. Historical bars may have been imported later, so this is reconstructed evidence.

Prospective comparisons require a fresh original Decision Desk sample in the first minute of a clock and profiles ending on the immediately previous trading day. Spot timing can differ slightly from the bar boundary. Missing or half-day comparisons remain absent. Only same-day rows within existing desk eligibility are compared at settlement. The cost floor is $0.65 commission per leg in aggregate plus $1 friction per leg, retaining any higher recorded total commission. Risk denominators use original maximum loss. Repeated decisions do not represent independent portfolio returns.

## Initial replay through December 23, 2026

112 test dates per clock beginning July 15. Lower Brier is better.

| ET | Same-clock baseline | Neighbors | Logistic | 90% band coverage |
|---|---:|---:|---:|---:|
| 10:30 | .24704 | .25150 | .25061 | 88.39% |
| 12:00 | .22621 | .23285 | .22864 | 88.39% |
| 14:00 | .12999 | .13238 | .13045 | 89.29% |
| 15:00 | .07468 | .07562 | .07403 | 88.39% |

The logistic comparison was added after inspecting neighbor results. Reserve untouched future sessions before considering promotion. No evidence here establishes improved profitability.

## Follow-up experiments · December 24, 2026

The following updates supersede the initial deferrals for extreme values and boosting. The prediction target remains a half-percent adverse move. Fit eight shallow residual trees with learning rate 0.15 and at least eight observations per leaf, on the same lagged features as the logistic forecast. Estimate the 95th percentile of the absolute move to close with a generalized Pareto excess model over the empirical 80th percentile. Require 100 prior sessions, 20 positive excesses, positive variance and shape strictly between −0.5 and 0.5. Invalid fits are absent. This tail measure is independent of directional reversal probabilities.

| Eastern | Baseline Brier | Boosted Brier | Absolute move threshold exceeded |
|---|---:|---:|---:|
| 10:30 | .24704 | .25008 | 8/82 |
| Noon | .22621 | .22515 | 5/82 |
| 14:00 | .12999 | .12687 | 4/82 |
| 15:00 | .07468 | .07420 | 7/82 |

Each Brier comparison uses 112 reconstructed dates. Selection of experiments followed prior replay inspection. The same historical dates cannot establish independent replication. The 5% exceedance target was missed most at 10:30.

The daily validation study compares a single spread per observed date. Archived baseline selects the first available rank. Filtered rules wait for the first quarter-hour with a qualifying candidate and maximize positive modeled edge per dollar at risk inside that slot. Require 20% reward to risk and at most $500 risk. The stress rule qualifies at twice the recorded slippage allowance. Apply regular and doubled slippage to each fixed selection separately. Drawdown uses daily settlements starting at zero. No replacement after a loss. Skip days count as zero. Missing sessions never count as zero. Paired mean differences use 2,000 deterministic circular five-session block resamples after 30 dates and 20 selected trades. Intervals are descriptive and cannot authorize promotion.

Eight observed sessions yielded six wins on eight first picks, net −$389.40 and $412.50 drawdown. Both filters selected five trades with four wins, net $1.50 and $283.30 drawdown. Doubling slippage changed the filtered net to −$8.50. No interval yet. No evidence of dependable net profit.

Separately, prospective shadow scoring uses the first eligible same-day desk row per sampled anchor and retains the earliest anchor where that row is a credit vertical per settled day within the last 240 half-hour observations. Simulate skipping a bull put on an up day or bear call on a down day when boosted adverse probability exceeds the same-clock baseline. Never fill, rerank or amend the original row. Fresh samples, prior profiles and verified settlements are required. Missing tape events, index levels and dealer-side information still preclude verified Hawkes intensities, futures cash basis and signed dealer positioning. Existing minute counts do not identify event times.

Local Qwen receives aggregate daily results and clock diagnostics via the queued historical review. The risk label only displays for matching aggregate results. The analyst and skeptic may receive bounded boosted and tail diagnostics. No price, score or execution gate is changed.
