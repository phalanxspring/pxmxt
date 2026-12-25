# L.321–360 · QQQ historical futures replay

This research is isolated from orders, execution policy, probabilities, live ranking weights and model training. Low maintenance is the default. Only the paired owner sees aggregate research under Historical replay. Work runs in the opted-in, after-hours historical worker.

## L.321–330 · Availability and imports

The first run fixes the previous completed session and requests up to nine calendar months. The Schwab client documentation describes stock and ETF history only. Probe the current and next dated quarter during a rollover month, limiting each call to 28 days, at most one request every 15 seconds. Two attempts with no usable history stop further requests per product. Strict symbol, time and price checks remain in force. Empty or failed responses provide no historical evidence. No live quote or ETF is used as a substitute.

The local free sample input consists of the original FirstRate Data [NQ](https://firstratedata.com/i/futures/NQ) and [ES](https://firstratedata.com/i/futures/ES) sample archives stored privately in ~/Downloads/L321-research as NQ.zip and ES.zip. Pinned digests identify the December 2026 edition. Changed downloads require review. Do not distribute the archives. Use individual Z26 minute rows only. Treat bar starts as Eastern time, consistent with the observed cash-session volume peaks. Use five complete minutes, never interpolate unsigned volume. Retain the final price and summed volume keyed to UTC bar end. A missing minute removes the whole five-minute bar.

The private futures-history-v1.sqlite file tracks requests, bars, sessions and blind review jobs. Prefer matched Schwab pairs, otherwise use matched free pairs. Choose one shared quarterly expiry for the day by maximizing the smaller of the two prior cash-session volumes, requiring at least 10,000 contracts in each. This is a research liquidity screen. One available expiry cannot establish which contract led the market during rollover. Avoid cross-session returns, cross-provider pairs and intraday splicing. The study is a fixed historical import. The existing index futures sampler continues collecting prospective observations independently.

## L.331–340 · Measurement

Use fully completed bars to calculate 5m and 15m percentage moves, acceleration in percentage points, NQ minus ES, contracts per minute and relative pace. If the preceding QQQ observation is within 270–330 seconds, compare with QQQ too. Report Pearson correlations with the previous, contemporaneous and following QQQ five-minute returns on a common grid. These are descriptive, autocorrelated observations. No aggressor side, depth, trade count or historical tick sequence can be recovered from these bars.

## L.341–350 · Options replay

Use quarter-hour slots with another archived scan 900 ±30 seconds later. Preserve original ranks among finite-risk rows with maximum loss through $500 and archived net POP at least 60%. Exclude uncovered short calls. These are research filters and do not establish ticket eligibility. One contract per leg. The archived baseline is the first eligible row. Momentum takes the first row aligned with both five-minute moves. Activity also requires nondecreasing NQ volume and aligned 15-minute NQ movement. Both fall back to the baseline if no row qualifies.

Cross executable bid/ask sides at entry and exit using the existing replay engine, including size, identity, expiry and assignment checks. Charge $0.65 commission per contract per side and $0.01/share slippage per side. Exclude missing baseline or selected marks from each paired comparison. Output net P/L, paired change, drawdown, win rate on trades, average loss, profit factor when defined and avoided losses. Abstention is zero exposure. Absolute totals on different matched subsets are not directly comparable. This is a fixed 15-minute exit experiment, not an expiration settlement study.

## L.351–360 · Model and validation

Qwen 14B receives frozen candidate metrics and futures evidence only. Neither subsequent quotes nor simulated results are in the model input. Save a structured rank or abstention and reason. A separate combined method requires positive modeled expectancy and the activity screen for the Qwen selection. Unavailable inference remains pending for automatic after-hours retry. No remote fallback.

Do not promote based on the short rollover sample. Compare later dates out of sample and assess liquidity, execution-cost sensitivity, distinct sessions, missingness and selection bias. Browser fixtures, offline tests and aggregate diagnostic results are preserved separately on NASDAQ. Database schema changes are limited to the private study file.
