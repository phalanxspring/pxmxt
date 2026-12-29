# Unattended paper study

The hosted server starts three tasks with its lifespan. One watches open trials. The others independently evaluate scheduled QQQ and NDX snapshots during NYSE regular hours, including early closes. These are independent one-contract experiments, not a funded portfolio or a brokerage simulation of assignment or margin. No live order interface is called. The paired owner's report is under Paper orders → Automatic paper trading → Daily P/L. While open it refreshes every 30 seconds. It also supports the most recent 90 recorded session dates.

## Eligibility

QQQ uses the existing five-minute research sample. NDX requests one same-day chain for $NDX per eligible five-minute slot, with at most one transient HTTP retry as described below, and only considers verified NDXP PM contracts. AM settlement, malformed identities, delayed chains, missing fresh prices, and insufficient size are excluded. /NQ is unavailable until verified futures-option quotes can be sourced. No proxy is substituted. No scan after 20 minutes before the close. Each slot is claimed before requesting data and is not retried across restart.

The worker screens four verticals and four standalone strategies. Naked calls cannot open. Short puts must satisfy the same bounded risk cap. Sampled contract size must be at least one on both sides, quoted spread no more than 15% of midpoint, age at most 15 seconds and leg skew within two seconds. Net modeled risk is capped at $500 per simulated position. Modeled net POP must be at least 60% and finite maximum reward at least 20% of risk.

The research estimator uses a common arithmetic mean IV across legs, zero carry, lognormal terminal probabilities and the scheduled close. Per leg, charge $0.65 commission and a minimum $1 modeled slippage each way on top of crossing displayed prices. EV may be negative for exploratory comparisons. The deterministic shortlist uses 70% net POP and 30% tanh of EV over risk. Qwen receives only aggregate metrics, ticker and previous completed session summaries by strategy, up to 20 prior trading dates. It classifies candidates for study. A missing model verdict blocks new entries, never the independent exit task. The model is not retrained. A fresh inclusion verdict creates a pending signal. The first synchronized executable observation more than 250 ms after the verdict is screened again at crossed prices with the original spot and IV. The oldest signal input may be at most 15 seconds old. Missing quotes expire without entry. A failed risk recheck rejects that signal.

## Management

The independent watcher checks up to 32 pending and open option legs per quote batch, no more than one batch per 15 seconds, while signed out too. Exits use post-entry quotes. Take profit at 30% of maximum gain, or 30% of modeled risk on uncapped long calls. Stop at 25% of risk. Begin closing 15 minutes before regular close. These are sampled triggers, not guaranteed prices. A gap may skip the stop. No usable price through close means unresolved, excluded from realized net and win rate. The database retains the last usable mark, opening terms, timestamps and outcome. Open and unresolved marks are not realized.

Storage is separate from existing receipts in automatic-paper-v1.sqlite under the local research directory. The enabled research marker and a 5 GiB free-space reserve govern new scans. A pause-auto-paper file in that directory blocks new entries while exits continue. The pause-ai marker also prevents new model selections. No separate service restart is required to pause entries.

## Interpreting results

The report groups all closed outcomes including break-even in the win-rate denominator. Review coverage, missed data and trades per strategy alongside net dollars. These rates characterize the selected samples only. The total is a sum across independent experiments, without combined margin or correlated exposure limits. A no-match row is not a loss. Live quotes, chain formats, model availability and the exchange calendar determine actual coverage.

## Event-driven fills

The existing regular-session research socket subscribes to LEVELONE_OPTIONS for the same bounded contracts. Require explicit non-delayed status per symbol before using incremental updates. Stream observations expire at two seconds with 250 ms maximum leg skew. The independent 15-second REST watcher requires real-time quotes at most five seconds old with two seconds of skew. The two feeds never supply different legs of one fill. The first feed to provide a qualifying observation can advance the shared ledger. The queue holds 64 snapshots and logs overflow. Polling alone may miss short-lived signals.

Exit triggers persist through restart. Each leg needs a quote more than 250 ms after the trigger to close. A profit trigger can realize a loss. Price one contract at displayed bid when selling and ask when buying, subject to displayed size. Add 10% of each quoted spread in contract dollars for each side, doubled at minimum displayed size one, with a $1 floor. Initial screening assumes the same allowance at exit. Recompute exit costs on each mark. Positive entry drift measures gross deterioration from decision cash. Positive exit drift measures net deterioration from trigger P/L. Neither is charged twice. Reported delays include sampling and processing time.

Latency and impact are test assumptions. Simultaneous leg fills, actual routing, queue priority and complex-order book improvement remain unverified. Compare stream and fallback coverage over multiple sessions before calibrating.

## Execution history in Qwen decisions

Both the paired owner's fresh one-contract Discovery comparison and the automatic include/skip review receive the same strategy-level summary for QQQ or NDX same-day options. Discovery links eligible ranks only. The model uses this advisory evidence to compare similar opportunities and consider skipping fragile entries. Raw quantitative ordering, EV, POP, risk screens and protective exits stay independent. The Calculations inspector shows supplied evidence when available. This is input context, without model retraining.

Use the last 20 prior recorded scan dates per ticker. Require five measured closed automatic trials across three dates per strategy. Exclude today's trials, legacy fills without instrumentation, unresolved cases and manual trades. The existing prior closed-results summary is separate and can overlap. Insufficient execution data gives no execution preference.

Median delays measure decision to observed entry and trigger to observed exit. The slow group has either interval at least two seconds. Mean gross equals mean net plus recorded round-trip costs. Modeled slippage excludes commissions of $1.30 per leg round trip. Count gross wins reduced to zero or losses. Positive drift indicates deterioration. Never charge drift or historical costs again. Strategy selection, feed coverage and market conditions confound comparisons. The thresholds are provisional and do not establish statistical significance.

## Portfolio safeguards

Paper orders → Portfolio safeguards. All five limits start off with unset thresholds. Values may be saved while disabled. Each checked safeguard requires a positive threshold and saving with a checked control requires confirmation. Dollar values are stored in cents. Count limits require whole numbers. The paired owner may load and save through /dashboard/paper-limits. Writes require same-origin POST, a custom header and the current revision. The one-worker dashboard serializes fills and settings changes. A private file named paper-limits-v1.json in the paper research directory persists settings across restarts. A missing file means all off. Unreadable or invalid settings block new simulated fills while exit processing continues.

Limits apply after the existing quote and risk recheck, immediately before admitting a simulated fill. A blocked signal ends with its reason. The daily table separates limit blocks from stale and repricing failures. Settings affect pending entries at their next fill check. Changes never liquidate existing positions, edit receipts, alter Qwen decisions or affect manual orders, fixed-horizon research or broker execution.

- Daily net loss stops entries once cumulative realized net P/L reaches the negative threshold. It excludes open marks. This is an entry stop, not a guarantee of maximum daily loss.
- Total open risk sums modeled maximum loss at entry, including costs and the proposed position. Exactly the cap is allowed.
- Consecutive losses count negative closed results in close-time order, breaking ties by ledger row. Flat and profitable closes reset the running streak.
- Trades per day counts successful entries, including positions still open. Skips, rejects and unfilled signals do not consume a trade.
- Correlated exposure caps simultaneous bullish or bearish modeled open risk when QQQ and NDX both contribute in that direction. No opposite-side offset or estimated statistical correlation is used.

The main automatic book pools QQQ and NDX. Primary, Control and Challenger each use the same settings independently and hold only QQQ, so cross-ticker overlap is inapplicable there. Daily counts reset by Eastern trading date. Realized loss and streak checks consider any breach so far that day at the current thresholds. A later win alone cannot clear a breach. In contrast, open-risk capacity is released as positions close. The original per-trade rules always remain in effect.

## Opening checks

During the final idle minute before the scheduled NYSE open, both the shared stream worker and the paper polling watcher shorten their sleep to the remaining interval. The watcher also accounts for time spent checking the ledger. This does not alter market permissions, reconnection backoff during the session, fallback rate limits, quote freshness or the 32-contract budget. A wake at the open does not guarantee a connection or fill. Check the first stream sample and any pending signals against the fallback poll timestamp independently.

## NDX chain recovery

Only the scheduled index scan can retry HTTP 408, 500, 502, 503 or 504 once. Wait two seconds outside the client lock or honor a longer Retry-After up to eight seconds. Skip the retry on unsupported headers, longer waits, rate limits, authorization failures, a pause, or the end of the scan window. The original slot remains claimed. All identity, market hours, freshness, size, pricing, model and execution checks remain in force. No reconstruction of missed opportunities.

The local scans.details JSON may include _index with the first transient status if retried, verified PM book count, fresh spot flag, eligible book count, qualifying strategy count and valid model verdicts. A terminal HTTPStatusError records the numeric response status in scans.state. Authentication exceptions from the client remain separate. No response text, request address or token is captured. Earlier rows have no supplementary counts.

## QQQ chain recovery and automatic holdings

The scheduled QQQ collector maps several market data errors to 502. Only confirmed HTTP 408, 500, 502, 503, 504 or upstream read/connect timeouts can trigger one additional read. Honor integer Retry-After up to eight seconds with at least two seconds between attempts. Skip unsupported delays, rate limits, authorization errors, validation failures and unclassified responses. Recheck slot, collection toggle, storage and session deadline. Discard partial volume data. Store one snapshot only, with recovered_from when applicable. A missing slot remains missing and cannot generate a retrospective entry.

In paper mode, Holdings reads the paired GET /dashboard/paper-session?holdings=true every five seconds while visible. Today's open operational positions appear alongside separately labeled comparisons. Only operational positions count toward the heading. Expand a strategy for legs, entry cash, modeled risk, exits, costs and last mark. Marks older than 20 seconds carry a warning. Closed and unresolved trials are excluded. The existing automatic trading history and comparison reports remain separate from manual receipts. No simulated entry can route to Schwab.

## NDX filter counts and closed fills

Paper orders → Automatic paper trading → Daily P/L shows the latest NDX scan with diagnostics when available. Each exclusion is counted at the first failing check. Metadata exclusions precede contract checks. If index freshness or the session gate fails, no strategies are evaluated. For each eligible contract the scanner examines standalone positions and same-side vertical combinations. Each candidate has one outcome per strategy, including qualified candidates before best-per-strategy selection. Qwen only sees the qualifying shortlist. No threshold changes. Prior scans without diagnostic data cannot be reconstructed.

Holdings in paper mode also shows the current Eastern date’s completed simulations in a separate table. The heading totals only operational closes. Neither managed comparisons nor unresolved positions contribute to that total. Open rows update independently of closed fills.

## Scheduled NDX index price fallback

The first instrumented regular-hours scan passed the 64 PM contracts to the scanner but failed the underlying price check. For a verified same-day chain only, if the underlying price or quote timestamp is invalid, stale, future or outside the current session, allow one standalone $NDX quote read inside the scan window. Require the exact INDEX identity, explicit real-time status and positive lastPrice with corresponding tradeTime within 15 seconds and within regular hours. Do not use a bid timestamp for a last price. The quote is outside the chain retry loop. Keep every option leg freshness, size, spread, risk and return check. The scanner records source and reason codes, never raw broker responses.

### Schwab transport compatibility

The installed OAuth client can use httpx2 even when httpx is installed. Recognize both exception families for scheduled QQQ and NDX diagnostics and the existing bounded transient retry. Keep existing deadlines and retry limits. Never retry authorization errors, rate limits or unclassified failures. Save fixed categories and numeric status only, never response content.

## QQQ net profitability study · December 29

Paper Orders → QQQ · Profitability and Qwen decisions uses the paired read-only session route. The December 29 diagnostic recognizes the scheduled collector's exact upstream HTTP 429 category for missing QQQ payloads. No extra requests, retry or credential handling.

The operational closed-fill replay checks one bullish and one bearish position at most across strategies. Simultaneous entries use modeled net EV then strategy name. A blocked trade does not consume capacity. Compare $15 minimum target and twice estimated costs, an adverse 0.30% move in 15 minutes or reversal with opposite 0.15% moves over 10 and 5 minutes, and positive net expectancy separately and together. Missing price history is excluded from matched regime tests. Net score = (20 × modeled net EV + n × prior mean net) / (20 + n). Prior measured QQQ strategy closes use the execution-history gate of five over three earlier dates within twenty prior scan days. Prior estimates are observational. Never deduct costs again.

Compare 10/15/20% stops at observed pre-exit marks, excluding paths without coverage. Compare 40/45/50/60/75% targets on bounded original target exits with existing protective stops, limited 15–20 minute extension and overlap exclusions. These are independent fixed-entry tests. No replacement trades. Five-minute same-mark approximations miss intrabar moves. No trading is zero exposure and has no win rate.

After the original three QQQ decisions and managed start, run at most one local comparison review per eligible slot. Snapshot prior-slot operational exposure and current pending older signals. Rank by net dollars. Select one eligible strategy or skip. Distinguish mandatory skip, voluntary skip, unavailable and late. Store separate qqq-profit-review-v1.sqlite with candidate summaries and verdicts only. Score fully priced slots against the original Primary includes on the same delayed five-minute outcomes. Slot P/L and managed exits are different experiments. No backdating, retraining, broker actions or changes to active rules, defaults or safeguards.

### Single-session operational caps
An optional local operational-limits-YYYY-MM-DD.json under the research root uses the shared Settings schema (dollars in cents). Only the exchange session matching that filename applies these additional limits at operational entry. Tighter shared caps prevail. Managed studies, existing exits and manual tickets ignore this overlay. The paired safeguards panel displays today's Eastern overlay on load. Invalid session settings block operational entries. December 30, 2026 uses $150 daily net loss, $500 open risk, three consecutive losses, 20 fills and $300 aligned cross-ticker exposure for an exploratory comparison.
