# L.821–1040 · First research release

## Operational boundary

The default remains Low maintenance. Existing risk gates, live order lock, broker subscription list, ranking and Qwen 14B remain unchanged. There are no new brokerage or paper ticket submission routes. Research results are modeled, never receipts.

| Milestones | Implemented in this release | Outstanding |
| --- | --- | --- |
| 821–840 | Best available QQQ and selected option books and futures midpoints sampled once per second on existing regular-session stream | Live coverage, gap and latency measurement |
| 841–860 | Private scheduled QQQ candidate ledger including missing outcomes | Interactive-only candidates and cross-session outcomes |
| 861–880 | Freshness, leg synchronization and size checks, five /NQ latency scenarios | Measured fills, queue position, partial execution |
| 881–900 | 5, 15, 30 and 60 minute exit estimates and first-minute net recovery observations | Tick-level continuous paths and exit stress validation |
| 901–920 | Session direction buckets relative to first saved observation | Matched volatility and liquidity regimes |
| 921–940 | Existing deduplicated expiration calibration comparison displayed separately | Independent probability calibration holdout |
| 941–960 | Local scheduled Qwen objection with five preceding available audit concerns | Matched recommendation attribution and outcome feedback |
| 961–980 | Walk-forward prior-day profitability screen with explicit abstentions | Robustness across costs, symbols and sessions |
| 981–1000 | /NQ local metadata-based put and call pair selection | Verified contract source, entitlement and live quote coverage |
| 1001–1020 | Automatic entry and exit on simulated paths only | Server paper integration after market data validation |
| 1021–1040 | Matched comparisons with equal day weighting | Prospective profitability validation on untouched sessions |

## Data and interpretation

The regular-session collector uses up to six scheduled QQQ options. Empty seconds represent missing updates. It retains at most the last 30 days of second samples on routine cleanup, with a 5 GiB disk reserve. Shutdown or disk failures can leave gaps. The private SQLite file execution-evidence-v1.sqlite also holds completed-day studies. No paid sources or additional streams are used.

The daily worker uses archived QQQ forecasts up to 25 per five-minute scan. Simulated one-unit positions cross displayed quotes, require two-sided size, a 15-second maximum age and two seconds of leg skew. Opening and closing commissions are assumed equal. The stress assumption adds $1 per leg per side for slippage. Exit time tolerance is 30 seconds. The one-second study requires quotes after the signal within three seconds and 250 ms maximum leg skew. Nasdaq top-of-book observations do not guarantee fills. No result is inferred for missing exits.

Historical Replay shows matched observations, not independent trades. The 15-minute challenger uses at most 20 archived trading days and requires three previous observed days per strategy, session direction and 10-point POP bucket. Direction changes at ±0.5% from the first archived price. It compares positive modeled EV candidates with at most $500 modeled loss by prior mean return divided by current risk. A nonpositive best prior mean means skip. Only paired outcomes are averaged, equally weighting days. This comparison is exploratory. Do not use it to promote a live policy.

## Local /NQ experiment

Run `.venv/bin/python -m app.analytics.nq_research < verified.jsonl` on a trusted research file. The first JSON object contains future (dated /NQ symbol) and contracts (at most 64 unique objects with symbol, future, expiry in UTC Unix seconds, right as put or call, strike). Each later line has now and books keyed by exact instrument symbol with the Quote fields from discovery-inspection.md. The caller must verify exchange, symbol, expiry, session, multiplier and real-time provenance first. Missing observations must be represented by clock updates. Contract metadata is never inferred from a futures midpoint.

Select one OTM pair per right at first eligibility by displayed friction relative to credit, then narrower risk. Each is an independent scenario at 0/100/250/500/1000 ms. Compare actual modeled net points and unresolved exits, not signal labels. Existing 10-point adverse move, immediate reversal, first net gain or recovery, 60-second review, 180-second maximum trigger and one-point cost allowance remain. Neither real-time operation nor profitability has been established.
