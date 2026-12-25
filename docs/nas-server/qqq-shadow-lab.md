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
