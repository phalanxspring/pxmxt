# Current development checkpoint

Assembled December 13, 2026 from the December 8 master continuation directive and December 13 terminal audits. This is the last recorded software baseline, subject to verifying the actual checkout.

## E.7 handoff — December 13, 2026

GitHub main and NASDAQ matched e5e252a96bbbad7cd8d549f210e6c0199bae2194, a documentation-only child of the E.6 baseline. The owner accepted E.7.1 and requested integration and continued development. The original NASDAQ checkout at /home/nodeadmin/trading-platform now contains the verified E.7.2 and E.7.3 patches and E.7.4 observation metadata. These changes were committed as 6d6464a and pushed to main. No deployment was performed. See [validation evidence](10-development-evidence.md) and [remaining work](12-outstanding-issues.md). The seven backups remain unchanged. The NAS SERVER/pxmxt clone retains the pre-integration E.7.3 state. Continue from the original checkout.

## Accepted E.6 software checkpoint

The following checkpoint supersedes older development checkpoints contained in the existing project documentation.

| Component | Current State |
|---|---|
| Project | NAS SERVER |
| Host | nasdaq |
| Repository | `/home/nodeadmin/trading-platform` |
| Git branch | `main` |
| Git HEAD | `280648a` |
| Full commit | `280648abe1c7309718ea3450835eceea73144e1b` |
| Validated Git tree | `a937a5086b492a2f77c131c7d0a78da106734c5a` |
| Last completed milestone | L.10.8 E.6 |
| Next milestone | L.10.8 E.7.1 |
| Passing tests | 18,578 |
| Passing subtests | 25 |
| Failed tests | 0 |
| Known dependency warnings | 2 |
| Full regression duration | 117.28 seconds |
| Alembic head | `f2a84c71d905` |
| Python version | 3.13.5 |
| Virtual environment | `.venv` |
| Modified tracked files | 0 |
| Staged changes | 0 |
| Untracked temporary artifacts | 7 |
| Production API service | Inactive |

### Latest commit

`280648a — Implement expiration-aware portfolio risk and monitoring integrity`

Commit statistics:

- 107 files changed.
- 38 existing files modified.
- 69 new files added.
- 31,178 insertions.
- 531 deletions.

The committed Git tree was verified to match the validated staged tree exactly.

All development through L.10.8 E.6 has been committed.

No remote Git push, production database migration, or production service restart was performed as part of this milestone.


## Repository handoff
- GitHub: https://github.com/phalanxspring/pxmxt (verified during E.7.1).
- NASDAQ checkout: /home/nodeadmin/trading-platform.
- Documentation-only commits may follow 280648a. Verify ancestry and diff against that baseline, and record the new documentation commit separately from the software baseline.
- No regression suite was rerun while preparing documentation. No current production service check was performed.
- Historical 5197f78 / 414 tests is superseded by this baseline.
- Development authorization does not cover commits, pushes, production activity or brokerage execution.

## L.10.8 implementation handoff

E.7.5 through F published in d30b33e. G through I software validation passed with 18,733 tests and 25 subtests. See document 10. L.11 starts with read-only, synthetic account integration. No deployment authorization.

## L.11 working checkpoint

L.10.8 published in a027861. Read-only account development passed 18,748 tests. Repository Alembic head bf913c2a8e71, production state unknown. See documents 10 and 16 for limits.

## L.15 UI entry point | December 13, 2026

L.11 published in a0d2fde. Offline replay, market context and research-only comparisons passed the 18,774-test regression in document 10. The next development slice is the authenticated web application. UI implementation has not begun. Use the authenticated API and synthetic fixtures, show observation time and unknown states, and preserve separate portfolio risk review. See documents 12, 13 and 16. The owner authorized tested commits and pushes through this handoff. No production, brokerage or live inference activity was performed.

## L.15 first dashboard implementation | December 13, 2026

Development now includes /dashboard with seven read-only views and a temporary in-memory bearer flow. The software regression passed 18,775 tests plus 25 subtests. See document 16 for use and document 12 for remaining UI and authentication work. No deployment performed.

## L.15 risk view | December 13, 2026

Eight dashboard views now include owner-scoped archived portfolio risk and modeled cutoffs. Scan controls are transient. Full Python regression passed 18,785 tests and 25 subtests. Documents 10, 12 and 16 describe evidence, limitations and operating assumptions. Integrated Authentik browser sign-in and mobile validation remain open.

## L.15 responsive dashboard

Three Firefox viewport sizes passed the synthetic workflow after focus and navigation updates. See document 10. Remaining priorities include Authentik browser integration, real device and assistive technology checks, and trusted input ingestion. No production activation.

## L.15 local Qwen demonstration

The synthetic Options Lab runs separately from the authenticated application. See document 16 for startup and document 10 for live inference evidence. The trusted development launcher selects the private endpoint for that process only. The saved environment was left unchanged.

## Schwab and paper trading

Authenticated dashboard development now includes ticker suggestions, quote snapshots and confirmed vertical simulations. The local development process used 127.0.0.1:8766/dashboard with temporary storage. The separate Qwen lab on port 8765 remains synthetic. See documents 10, 12, 16 and 17 for validation, UI behavior and execution boundaries.

## Authentik browser sign-in

The paper dashboard now has authorization code sign-in and manual bearer fallback. Provider registration and interactive verification remain open. See documents 10, 12 and 16.

## Hosted paper application

Use https://api.nasdaq.it.com/dashboard for the single running application. The old loopback addresses are retired. See documents 10, 12 and 16 for evidence, admin actions and update procedure. Public callback validation reached the FIDO2 login flow. Trading remains simulated.

## Discovery availability

The hosted dashboard distinguishes stale underlying observations from other service failures. After-hours scans can still reject stale data by design. See documents 10 and 16.

## Automatic discovery

The hosted dashboard now streams periodic ranked snapshots on ticker and filter edits. See document 16 for controls and document 10 for tests. Authenticated tunnel timing and real market-hour feed behavior remain to be observed.

## PXMX-T redesign

Single hosted dashboard updated with black and red styling, grouped navigation, paper fill filtering, session discovery history and authenticated connection checks. See documents 10 and 16 for coverage and limits.

## Qwen in live Discovery

The hosted paper dashboard supports snapshot-linked comparisons for verticals and single legs. See documents 10 and 16 for validation and scope. No migration or brokerage permission change.

## Last-session previews

Discovery now includes near-term contracts and displays stale session quotes as view-only with ticking ages and the next scheduled open. See documents 10 and 16. No changes to execution, authentication or persistent storage.

## Qwen preview analysis

Qwen now compares ranked last-session opportunities in view-only mode. The preview banner, quote ages and order restrictions remain in place. See documents 10 and 16.

## Scheduled Discovery filters

Discovery starts with the QQQ long put preview outside regular hours and restores regular filters at open. No order policy or provider changes. See documents 10 and 16.

## All strategies

Both session presets now default to All strategies. The previous QQQ long put and SPY bull put selections remain available as individual filters. One dropdown sets the inclusive expiration window through 60 DTE. See documents 10 and 16.

## Full displayed Qwen review

Live Discovery sends up to all 25 displayed results in a single local inference. The model selects two ranks and a reason. The dashboard calculates the explanatory figures from the same snapshot. Stale previews remain view-only. See documents 10 and 16.

## Discovery details and read-only Live Trading view

The header switches between paper simulation and read-only market viewing. Live rankings have per-result Qwen context and observed and modeled P/L. Schwab depth awaits live entitlement verification. No local signed-trade file was found. See documents 10 and 16 for validation scope and data handling.

## L.25 Discovery

The black and red dashboard now shows a compact scan toolbar, stale warning and quote ages, Qwen comparison and sortable opportunities with expandable details. Advanced Filters contains manual quote and scan controls. Both modes are view only. This supersedes earlier hosted paper ticket instructions.

## L.26 Research

Four Research views replace manual run entry. Start live Discovery with Qwen enabled to collect owner-scoped samples. Search by ticker and UTC dates. Session previews remain visible and unscored. Five-minute simulated marks require continuing coverage of the same contracts. Historical offline reports remain available through Browse archives. See document 16 for methodology and document 12 for coverage limits.

## L.27 Order input

The Discovery ticket supports local single-leg and vertical what-if previews. Both modes retain the L.25 hosted execution lock. No broker account access, submission, schema or credential change.

## L.28 Schwab observations and clocks

A single paired Authentik owner can choose a masked Schwab account in a ticket, retrieve balances and request a non-executing preview of a fresh ranked draft. See document 16 for pairing. Both trading modes remain locked. UTC, Eastern time and the market countdown are shown together.

## L.28.1 Ticket readability and Schwab access

The paired owner sees explicit Schwab account authorization errors in the Schwab section. Account discovery succeeded on retry. Selected balances and projections remain unverified. The Order, Schwab, Legs and Risk & fees sections share local draft values. Both modes remain execution-disabled.

## L.30

Select a masked account in the header to start read-only monitoring. It continues after logout until paused in Holdings. Both execution modes remain locked. See documents 10, 12 and 16 for evidence, limits and process state.

## L.31

Open Forecast in a live discovery ticket for side-by-side scan and draft metrics. Risk & fees controls local assumptions. Both execution modes remain locked. See documents 10, 12 and 16.

## L.32 and L.33 initial scope

QQQ regular-session read-only collection authorized at five-minute cadence including token refresh. See document 16 for enablement, storage and comparison semantics. Paired owner can refresh the status in Research → Market Intelligence. Review/submission prototype lives outside the deployed application in review/submission.py. Live execution stays locked. No orders authorized.

## L.41 research checkpoint

Research → Model Lab reads archived QQQ snapshots only. Latest sample advances the observation. Collection remains independent of sign-in. No new broker scopes, data sources or trading authorizations. Prior to the first sample the lab waits. See documents 10, 12 and 16 for validation, assumptions and coverage.

## L.51 checkpoint

Use Research → AI Research for inference telemetry and QQQ background reviews. Discovery displays row-level Qwen tags and Holdings shows trend and reason indicators. Research remains read-only. See documents 10, 12 and 16 for test evidence, operational assumptions and limits. Authorization remains unchanged for Schwab and execution.

### L.52–L.67 · 2026-12-13 local

Starting release 8ded35e. Research → Operations contains the first bounded implementation described in documents 13 and 16. Authorization covers one verified paper restart, comparison quotes and official feeds. TRADE history is limited to the selected account, on demand, preceding 30 days. No order path enabled. Check deployed REVISION and service health against the release log in ~/Downloads/l52-67.txt. See document 12 before interpreting model results.

### 2026-12-14 · Discovery and paper holdings

Base eb78ace. The owner requested confirmed simulations in Paper Trading only and authorized one deployment restart. Live execution stays disabled. Discovery retains up to 50 selected contracts and Qwen winners within a running scan, marks departed quotes stale, and orders current picks ahead of prior snapshots by modeled net POP, expected net P/L and selection count. This is deterministic comparison of Qwen selections. Open a fresh vertical ticket in paper mode, use Place paper trade, review the server price and confirm. Holdings lists each persisted simulated fill as an expandable strategy. Source and validation notes are in documents 10 and 16.

### 2026-12-14 · Stable live Discovery

Starting release 38ffd6a. Added bounded scrolling, UTC receipt timestamps and scheduler usage to the signed-in dashboard. Verified the existing QQQ all-strategy 0–60 DTE worker starts with the hosted service independently of sign-in. The original five-minute regular-session schedule and peer quote permissions remain unchanged. No second scan worker, broker writes or database migration.

### 2026-12-14 · Dashboard navigation

Discovery now defaults to Today only. Each workspace retains its filter controls in memory while signed in. Leaving Discovery stops the foreground stream. Returning checks the market session and resumes a previously active scan with fresh data if allowed. Paused scans remain paused. Session transitions still apply market presets. Reload, disconnect or timeout clears transient selections. The unattended QQQ collector retains its independent 0–60 DTE window.

### 2026-12-14 · Continuous Discovery

Supersedes the prior foreground-only behavior. An active dashboard Discovery scan now remains subscribed while navigating to Holdings or other dashboard tabs. The Discovery navigation item displays Live or Retry while away. Current marks and reviewed selections update in memory. Return renders the latest still-valid snapshot and marks missing picks stale. Reopening a tab never repeats a confirmation or opens a ticket. Use Pause live to stop. The authenticated page owns the scan. Logout, session expiry and page unload end it. The server-side scheduled QQQ worker remains independent.

### 2026-12-14 · Automatic review recovery

Base bcf63ae. QQQ and paired Discovery catch-up runs on the hosted research worker without a browser. Research → AI Research displays pending, retrying and completed retrospective reviews on refresh. Existing five-minute QQQ collection, comparison quote permissions, issuer configuration and execution restrictions remain unchanged. Source details in document 16 and limitations in document 12.

### L.68 · Offline QQQ retrospective comparisons

Base 007bfeb. Run `python -m review.backfill_outcomes /path/to/isolated/archive --limit 500` from the repository in the configured environment. Input is a trusted, consistent archive copy containing samples.sqlite and backfill.sqlite. The tool opens both read-only. Default selection is the latest 500 completed QQQ review jobs by observation time, maximum 5000. Regimes, pending reviews and owner-specific Discovery snapshots are outside this cohort.

Read counts before the mean. The denominator is paired reviews only, including unchanged picks. Positive differences indicate higher modeled dollar P/L for the Qwen pick relative to original rank one on that snapshot. The collector estimates entry on the quoted side and subsequent midpoint less modeled commission. Missing marks, invalid joins and missing baselines have no assigned profit or loss. These results cannot establish execution quality, independent sample size, prospective accuracy or expiry probabilities. No dashboard wiring or service restart is required. See roadmap L.69 for stratification.

### L.69–L.74 · Shadow research

Base 1a621bc. The existing enabled research worker maintains a private shadow-v1.sqlite file under the local QQQ research root. No production schema migration. Inputs are read-only local samples, prospective reports and completed QQQ replays. No additional Schwab, account, news or inference requests. The worker processes up to 32 observations per indexing pass, retrying transient failures and suppressing invalid records. Initial catch-up can take multiple passes. Pausing research also pauses these updates.

Research → AI Research → QQQ strategy memory shows preparation time, coverage, strategy groups, matched retrospective and timely Qwen comparisons, calibration and frozen shadow results. Discovery → QQQ shadow comparison uses the independent unattended 0–60 DTE study, even when the interactive filter differs. Reopen to refresh. An active comparison requires a current five-minute record. Historical summaries remain labeled after session expiry.

The training horizon is at most 60 earlier observed sessions. Repeated combinations are collapsed by contract sides and identifiers within session and cohort. Each session contributes one mean. Current-session observations cannot train same-day predictions. The prior scheduled session must have at least 80% of its five-minute windows and a sample within ten minutes of close. Score only the immediately following original-leg mark 270–330 seconds later. A missing mark is never zero. Qwen decisions are compared after matching timestamp and feature rows. Replays remain descriptive and never enter prospective scores or the shadow training target. See document 13 for thresholds.

### Selected-account reported trade history

The Holdings label “Possible bear call spread” is inferred from two same-expiry positions in the selected broker account. It does not identify a paper receipt or a model decision. The owner-authorized local queue in app/services/reported_outcomes.py records a reported worthless expiry only after a unique expired bear call pair matches on the first subsequent position snapshot within 15 minutes. A partial response, ambiguity or no match ends the request without archiving. Current-day eligibility starts at 18:00 New York time. No automatic queueing, settlement or changes to brokerage records. See History → Trade outcomes. The owner-scoped private file follows the selected account binding. Listed legs remain visible while the broker reports them. No model scores or paper fills change.

### Paper Day limits and reported fills

New dashboard vertical tickets submit day=true with explicit quantity and limit. The preview still requires a fresh eligible market, identity, size, policy risk and confirmation within 30 seconds. The confirmed Day order persists as paper_working. A single paper_order receipt takes precedence for a simulated fill or explicit cancellation. Session close derives expiration even across restart. Legacy callers retain the original immediate behavior. Fills includes manual_fill receipts distinguished by source. Manual entry timestamps are recording times. Unknown brokerage fees remain unknown and exit estimates for manual copies are gross. No broker order route or model labels.

Paper mode → Holdings shows working limits, price check and cancellation controls. History → Paper orders includes working, expired and terminal decisions. A fresh authenticated live Discovery scan for the same ticker can recheck working orders against its existing chain, with fresh eligibility, quote age, available size, price, risk and market-hours validation. No broker fetch is added to live scans. First eight working orders per ticker in creation order are considered, at most one fill per scan pass. No automatic rechecks while the scan is stopped, logged out, or displaying a stale preview. A manual check requests fresh market data. Refresh Holdings for later fills.

### Discovery refresh stability

Preserve page and ticket offsets during live frames and delayed reviews. Track visible expanded picks by contract key. Anchor expanded ranked rows when their displayed order changes. Keep space through temporary expiry or feed interruptions while removing stale controls. New searches and deliberate navigation retain normal reset behavior.

### Holdings and dashboard scroll continuity

Holdings, Notifications and Market Intelligence preserve reading position across automatic refreshes. Group and alert identity drive focus restoration. Transient monitor failures clear displayed data while reserving the prior space until recovery. Risk countdown and Operations mark expiry retain reading space. Discovery behavior remains covered. Navigation, sign-out and account changes reset private watch recovery.

### Workstation · L.75–L.83

Use Layout to preview changes, cancel, or reset and save. Only five display settings persist in browser storage under pxmxt.layout.v1. At 1040 CSS pixels and above the trade inspector and position book sit beside their work areas. Below that width, use inline rows and stacked positions. The compact menu applies through 840 pixels. Research sections default to All sections.

Charts show available server observations, up to 240 per series. Hover or focus a chart with multiple samples and use the arrow keys. The chart readout returns to the latest value on refresh. Grouping remains indicative and chart P/L belongs to the selected leg. The inspector follows matching contract identities. Dropped opportunities remain subject to existing pinned, stale and expiration rules. Live execution stays disabled.

### L.98 · QQQ closing forecast in shadow mode

The hosted worker reads newly saved, quality-filtered QQQ samples on regular NYSE sessions and respects the existing enabled marker and disk reserve. No additional chain subscription. The independent strike-v1.sqlite ledger stores one prediction per five-minute slot. Qwen receives market features, nearby strikes and any recent archived QQQ review headlines through the background scheduler. The pause-ai flag suppresses model requests. A missing review does not block numeric processing.

Twenty minutes after the scheduled close or later outside market hours, the worker checks pending forecasts against QQQ daily bars via the existing Schwab provider. The lookup covers at most 35 days back and retries once per calendar day after an hour if needed. A missing bar never becomes a label. The first accepted daily close is retained. No trade settlement or account access. The eligible training set contains at most 4,680 previously settled forecasts from earlier dates. No reconstruction of old forecasts.

Research → Closing Forecast polls once per minute. Inline estimates expire by the earlier of session close and six minutes after the source observation. The owner-only GET /dashboard/strike-forecast returns private, non-cacheable results. Full history shows 78 snapshots and evaluation uses at most 2,340 scored snapshots. The newest archive can remain visible as historical after the market closes. Live trading remains locked.

### Decision Desk · development checkpoint

The hosted lifespan starts the Decision Desk worker when this revision is deployed. It uses the existing QQQ enabled marker and disk reserve. It checks for a saved regular-session sample every 30 seconds and writes once per five-minute slot, starting at second 65. The ledger is qqq-research/decisions-v1.sqlite with a unique slot, frozen research payload, optional committee result and reference close. No application migration. Prior samples are not reconstructed as new decisions. Pausing AI leaves numerical studies active. No new order or execution endpoints.

Research → Decision Desk or the QQQ Discovery shortcut loads the latest scheduled shortlist. A rank of zero selects the shadow leader. The default $500 ES budget is an illustrative scenario input. Refresh explicitly to compare a different budget or rank. Sensitivities are per single strategy unit, with time measured in years and volatility in decimal units. Portfolio results expire separately from the comparison. The endpoint is private, read-only and available only to the paired dashboard owner. No holdings or account data are sent to the new Qwen roles.

Vertical scoring uses 50 + 50 tanh(dollar EV / 100) for absolute expectancy. The existing standalone and all-strategy profile sort remain controls. The separate research score gives 25% to probability, 20% to dollar EV, 15% to EV/risk, 15% to tail severity, 15% to liquidity and 10% to model agreement. These weights are assumptions. Numerical eligibility and portfolio availability are required before any shadow selection. The veto cannot promote a rejected candidate.

Optional data files are read beneath the existing local QQQ research directory. No credentials, account IDs or broker order IDs belong there. These files are inputs only and must not be committed.

- qqq-carry.json contains symbol QQQ, timezone-aware ISO as_of, rates as ascending [days, annual decimal rate] pairs and dividends as [timezone-aware ISO ex-instant, cash per share] pairs. The curve expires after seven days. Only the tree applies discrete cash distributions.
- qqq-breadth.json maps supported constituent or volatility-index names to at, previous_at, price and previous. Use timezone-aware ISO instants separated by approximately five minutes. The latest observation must precede the sample by no more than 90 seconds.
- qqq-executions.json is an array of anonymized QQQ records with symbol, strategy, start and resolved in Unix seconds, status filled, cancelled or expired, and optional slippage in USD per one strategy unit. Supply one observation per distinct request and include misses. The optional cost estimate is measured relative to modeled entry. Import only comparable cohorts. Paper receipts remain separate and are never substituted for broker fills.

### L.160 · Paper deployment candidate

Hosted workers run independently of browser login. With research enabled and storage available, execution-watch-v1.sqlite tracks up to six same-day QQQ contracts from a fresh scheduled sample, one quote batch at most every 15 seconds in regular hours. Decision Desk uses decisions-v1.sqlite. Both begin empty. Inspect Decision Desk for matched outcomes. Low maintenance defaults to 120 seconds. Simulations use 192 paths at five-second intervals for at most 30 minutes ending five minutes before close. Entry retention and exit EV are separate. Exit scenarios assume immediate entry and modeled round-trip fees. Presentation order may reflect difficulty while original scan ranks remain intact. Live execution remains disabled.

### L.176 · Probability and payout windows

Discovery uses Low maintenance and a 20% net maximum-profit / maximum-loss floor by default. Adjust under Advanced Filters and start the scan. The entry window is a diagnostic for finite risk and finite payoff. Its observed duration starts with the current sequence of qualifying frames and resets on disappearance or a long gap. The one-minute model assumes constant spot, IV and spreads with fading initial pricing basis. It stops at the first pricing or payout failure, expiry or the session close. A future price, probability or fill is never promised.

With research enabled, probability-v1.sqlite in the existing private research directory holds rolling per-login QQQ observations separately from five-minute Decision Desk observations. Short windows need the active Discovery stream. Stable POP requires three distinct observations spanning at least 15 seconds live or eight minutes scheduled. A gap above 45 seconds live or 390 seconds scheduled restarts the estimate. A five-point single drop or eight-point drawdown in six observations forces the warmed estimate to live. Consistency is a descriptive score. QQQ same-day Holdings alerts use individual standard legs, midpoint-implied volatility, zero carry and pre-fee cost basis. Review the entire position.

Decision Desk shows five-minute midpoint coverage, model dispersion and same-day expiry validation. Outcomes use frozen entry economics and subsequent closing bars. Compare the first paired live and stable prediction per contract set per day, weighting sessions equally. Calibration uses the first observation per strategy, contract set and POP decile each day, 20 initial sessions and at least 10 subsequent days with lower mean Brier error before exposing an estimate. No execution changes or application migrations.

### Paper ticket update · 2026-12-16

The paired paper ticket defaults to Market simulation and also offers Day limit. Only the paper control uses this selector. The separate local estimate and Schwab preview retain their own draft limit. Preview and confirm within 30 seconds. Market rechecks displayed sell bid and buy ask at confirmation and can simulate an adverse change. Day limits retain working-order behavior. Legacy submissions keep their existing terms.

A nonpositive expected net P/L at preview requires a visible research warning and a separate confirm_paper_research action. Ordinary confirmations cannot accept that preview. Positive previews cannot silently become research trades. Existing size, session, identity, freshness, 60% POP, maximum loss ($500), net profit potential and liquidity checks apply. Fills distinguishes manually reported Schwab copies, which use recording time and have no assumed fees. Live execution remains disabled.

### Decision Desk and Closing Forecast replay · 2026-12-16

AI Research → Qwen backfill shows missed analyst/skeptic reviews and closing forecast commentary. Each source has independent pending and completed counts. The latest 20 completions across all backfill types include original observation time and later inference time. A missing Decision Desk review needs at least one archived candidate. Closing commentary needs a saved forecast. Existing completed entries and abstentions are left intact.

The worker checks up to 40 records per source per indexing pass. It leaves one additional five-minute interval after each source slot for original reviews to finish. Distinct source and slot keys in backfill.sqlite make queued work durable. The existing worker retries unavailable inference after a 60-second delay and gives live work priority. Only the original model inputs are used, with no new market data, news or outcome lookup. Use the existing enabled and pause-ai controls. No order or broker interface is involved.

## 2026-12-16 · Fills and Holdings

In paper mode, open Holdings → View closed fills or History → Fills → Closed fills only. Expand a spread to inspect both contracts and UTC recording times. The summary counts reported maximum wins and losses on the displayed page and sums their gross P/L before fees. Actual fees remain unknown. Active paper entries have no reported closure and may still require reconciliation.

Manual outcomes are separate immutable paper_outcome snapshots keyed by authenticated owner and original paper_order series. The newest applicable report is joined before pagination. Closed copies cannot be marked again. No migration, account lookup, broker write, automated settlement or model score change. The independent Schwab positions feed can continue to display a matching position.

### Paired QQQ bear call reviews

Expand a reviewed receipt in Fills for its local Qwen retrospective. A reviewed version of a manual outcome supersedes the original for display while preserving its gross P/L, reported time and prior evidence. No settlement verification is implied. The paired Discovery stream checks for approved maximum win and loss reports in the latest 100 owner outcome versions once per stream. Only the fixed check identifier activates the advisory prompt. Historical prose, identifiers and trade details stay outside future comparisons.

Fresh QQQ bear calls include strike minus spot and the observed QQQ change between successive snapshots within the same stream, with elapsed seconds. The initial observation and gaps outside 1–60 seconds have no change value. A successful contextual comparison shows these inputs in Qwen's explanation. No changes to quantitative ranking, scores, order policy or model weights.

## QQQ advisory checks and abstention

Fresh Discovery and newly scheduled Decision Desk QQQ observations use the same local risk checks. Expand QQQ risk checks in the opportunity, retained pick, ticket or research card. Positive dollars/minute means adverse movement. Credit calls and puts also show signed distance to their short strike. Debit short strikes cap profit and do not trigger this warning. Reversal requires two opposing moves of at least 0.1% each, the latest adverse, using a same-session archive sample 150–450 seconds old and its predecessor 270–330 seconds earlier. Missing observations stay unknown. A rapid POP decline uses the existing stability signal. Low maintenance stays selected by default. Adverse reversal reduces that style's modeled fit by 10 points alongside the existing 20-point rapid decline penalty.

Discovery asks Qwen3-14B for ordinal comparison support from 0 (abstain) through 3 (strong). A withheld comparison remains inspectable but cannot create a retained or journaled pick. Weak support, nonpositive expected net P/L, an adverse reversal, a reached risk strike or a rapid POP drop withhold the preference. Missing Qwen review cannot create a recommendation. Decision Desk keeps its independent qualification rules and analyst/skeptic veto, with additional failure flags. Existing stale review mode is historical only.

Same-day expiry similarity groups match prior sessions by strategy and modeled POP decile, using the first contract-set observation per bucket and session. Nonpositive modeled expiry outcomes are counted. Retention asks how often positive five-minute midpoint P/L remained positive at modeled expiry. Both rates require at least 30 corresponding examples across 20 sessions before use in Qwen comparisons. Holdings separately shows a descriptive 60–90 second positive-to-positive frequency for profitable QQQ holdings using nonoverlapping observations and synchronized P/L for inferred spreads. At least ten intervals are required for a percentage. No account information is added to prompts.

## L.177–L.204 · News Intelligence

Research → News Intelligence presents an owner-only snapshot. Refresh to reload classifications, feed health and validation. The event countdown runs locally. Holdings and Notifications poll for current flags. News summaries in fresh QQQ Discovery and scheduled Decision Desk comparisons contain bounded signals. Each strategy has directional exposure. An adverse headline coinciding with a reversal prompts a risk review. News adjustments cannot raise quantitative POP or authorize execution.

The hosted lifespan starts collection separately from Qwen. The existing enabled marker and free-space reserve govern both. pause-ai pauses inference only. The private news-v1.sqlite ledger keeps reception, publication or detection, model and evaluation timestamps. Index and review queues survive restart. No account data is sent. Only the SEC adapter uses DASHBOARD_SEC_CONTACT in its request identification. No redirects or arbitrary URLs. No article body retrieval. New titles are untrusted data with bounded output enums.

Sources include Yahoo QQQ and one rotating issuer per cycle, one rotating SEC issuer, Fed monetary releases and speeches, BEA and BLS headlines and calendars, GDELT and Invesco weights. Fed/BLS feeds also remain available in existing Operations. Normal polling targets five minutes, with worker scheduling and network latency. GDELT targets 15 minutes, calendars hourly, Invesco every six hours. Selected issuers are NVIDIA, Microsoft, Apple, Amazon, Alphabet (both share classes), Meta, Broadcom, Tesla and AMD. GDELT times indicate detection. Alerting is polling-based. SEC filing type, item numbers and accession are metadata only.

The weighted signal uses directional sign, severity, relevance, source type, a 30-minute half-life and, when available, relative issuer weight capped at 5% exposure. Near-duplicates are archived but excluded from directional aggregation. Opposing material signals trigger a conflict flag. Classification delays over five minutes are retrospective and cannot influence live context. Headlines over 30 minutes old at review are excluded from live direction and prospective scores. Discovery can withhold a QQQ preference from 15 minutes before to 10 minutes after a calendar release, or when an adverse high-impact signal agrees with a recent adverse move and accelerating volume. Low maintenance remains the default.

Prospective evaluation starts on the first subsequent fresh regular-session QQQ observation, then requires three adjacent five-minute intervals. Gaps and replays do not count as successes. The hit rate is directional price agreement, not trade profitability or causality. At least 100 scored headlines across 20 sessions permit human review only.

## L.205–248 · QQQ Historical Replay

Research → Historical Replay → Refresh history displays the locally persisted coverage, gaps, model comparison, Qwen cases and option simulation. Enabled research runs unattended, outside the regular session, after a 30-minute closing delay and until the 15-minute premarket buffer. The first load requests nine calendar months ending with the last completed exchange session. QQQ gets daily and intraday candles, SPY/IWM/TLT/SMH only intraday. Bounded 30-calendar-day batches alternate through the five symbols. Missing days qualify for a single smaller retry after an hour. The existing client, OAuth protection and request lock remain in use. Historical data is stored in historical-qqq-v1.sqlite beside the other research ledgers. The 5 GiB reserve applies. Existing complete sessions are reused and no automatic purge is performed.

Five-minute regular-session candle start timestamps must match the full exchange grid, including shortened sessions. UTC storage, Eastern evaluation windows, positive finite OHLCV, daily QQQ close sanity check within 1% of the last bar. Delayed or incomplete data is counted separately. No forward ledgers are written. Each decision uses only the already completed bars. First sample at 10:00 Eastern. Hypothetical thresholds at 0.25%, 0.5% and 1% round outward to whole dollars. Subsequent high/low touches and closing-side outcomes do not imply actual options prices or fills.

After 20 historical warm-up sessions the expanding model compares favorable closes to a driftless log-return baseline using observed five-minute RMS volatility over the remaining bars. Matched observations use Eastern time, side, target distance, trend and volatility category. Ten baseline pseudo-observations shrink estimates. A separate smoothed touch rate uses one prior hit and one prior miss. The benchmark challengers condition on the latest 15-minute peer trend with 20 QQQ pseudo-observations. Combined uses (SPY + IWM + SMH − TLT) / 4. Compare Brier scores only on identical timestamps. Lower is better. Entry windows compare six hourly checkpoints on prior favorable-close rate minus touch rate, picking one per side at 0.5%. No premium or execution assumption is made in this selection.

The retrospective Qwen reviewer receives at most eight selected adverse closes or reversals with prior similar-case counts and aggregate model summaries. It cannot modify quantitative results. pause-ai defers the review without stopping ingestion. Historical screening requires 95% session coverage, at least 60 evaluation sessions and lower favorable-close Brier than baseline. That screen is independent of prospective requirements. Low maintenance remains the default and live execution remains disabled.

Only the independent option lane estimates P/L. The automatic adapter reads frozen decisions and chains from samples.sqlite. The optional offline Python interface app.services.history_options.replay_day(import_jsonl(path)) accepts UTF-8 lines with an aware at timestamp, a normalized QQQ OptionChain in chain and up to 25 contemporaneous forecasts using the existing collector format. Each forecast needs strategy, signed legs with id and side, net_pop and expected_net_pnl. Lines must be chronological and at most 8 MB each. No remote provider or dashboard upload is enabled. Fixed 5, 15 and 30 minute comparisons use existing bid/ask, size, quality and assignment exclusions, illustrative USD 0.65 per contract and USD 0.01 per share slippage per side. Repeated trials overlap and do not represent account returns.

## L.249–320 — First economic research implementation

Based on d612003. Uses the existing enabled flag, 5 GiB reserve, local time calendar gate and owner-only Historical Replay route. The economic-shadow-v1.sqlite ledger is separate from original samples, options, paper positions and model scores. Job status counts attempts including partial downloads. It does not measure whole-session coverage. Scan the coverage table and individual failure states before interpreting tests.

After completed sessions, import up to nine months of regular five-minute bars for the 155 additional allowlisted symbols, limited to reconstructed active dates for stocks. Five years of daily closes requested for QQQ, IWM, SPY, TLT and SMH on initial load, then incremental. One job at a time with a delay of at least five seconds. One retry after an hour per incomplete job per target day. Invalid session grids have a separate two-attempt cap. Failed transports leave sessions eligible. No new login, trading permissions or subscriptions. No background work during the market session.

Secondary sources for the October 22, 2026 basket and earlier effective changes are https://en.wikipedia.org/wiki/List_of_NASDAQ-100_companies and https://en.wikipedia.org/wiki/Historical_components_of_the_Nasdaq-100 . This is an approximate equal-count research reconstruction, not a historical index weight file. Configured March 1 through December 18, 2026. Breadth requires at least 90% of that date's roster. Volume participation sums share volume for advancing stocks and is not signed order flow. ETF group returns require all listed members. Overseas funds are US-session proxies.

The public worker uses fixed Cboe daily CSV, Treasury XML and BLS v1 URLs in economic_sources.py. Preserve changed observations with retrieval time. Use only the preceding exchange day's Cboe and Treasury values in replay. The first locally observed value can contain revisions. No monthly BLS values enter the models.

At completed hourly bars, use the 15-minute move and the existing QQQ trend, volatility and synthetic strike definitions. Each side tests a 0.5% target rounded outward. Baseline close uses ten volatility pseudo-observations. Touch uses add-one smoothing. Per-signal challengers shrink to the baseline with 20 pseudo-observations. Freeze all same-day predictions before updating counts. After 20 warm-up days require at least one prior match for each paired Brier comparison. Samples overlap. The retrospective session screen can select on complete end-of-day grids. No prospective credit.

Window history requires five regime matches per case. Select a time per side using at least 20 prior eligible observations and (favorable closes minus touches) / (count + 20). Report only trials with a matched regime on the selected day. No premium, trade direction recommendation or executable price. Daily correlations use available QQQ dates with both peer endpoints. Qwen3-14B chooses a follow-up signal and caveat from constrained fields. Pause-ai, foreground work and model outages defer the review independently of price collection.

## Three-session broad market snapshots

Separate market-snapshots-v1.sqlite under the enabled historical research root. Two durable batch reservations per five-minute Eastern trading-day slot from 04:00 inclusive to 20:00 exclusive. Target 20 seconds after the boundary. NYSE schedule determines regular open and close including shortened sessions. Sampling does not depend on a dashboard login or Qwen. No overnight or holiday requests. Slot reservations survive restart and have no same-slot retry. Missed quotes cannot be reconstructed from regular-session candles.

The 160-symbol fixed research allowlist includes 49 ETFs and 111 stock identifiers, including former constituents. Not all have a supported current quote. Retain bid and ask with quote time, real-time flag, optional sizes, cumulative volume and independent last-trade time where available. Exclude delayed observations, quotes outside the current slot or older than 30 seconds, invalid prices and future times from research signals. A fresh midpoint is not an executable fill. Coverage counts are per attempted slot, not a guarantee against missed slots.

The separate economic replay uses three unweighted ETF advancing fractions at completed slots. Compare fresh midpoints at 09:00 and 09:25, 09:30 and 09:55, and the preceding exchange session's 19:30 and 19:55. Require QQQ plus enough matched ETFs to cover 80% of the 49. The earliest synthetic prediction is 10:00 ET. No interpolation across gaps. Store the larger universe independently for later testing. Matched comparisons require previous matching days. Live rankings, low maintenance and disabled execution are unchanged.

## GDELT DOC API outage handling

The 15-minute GDELT poll retains the primary status separately. On transport, HTTP or parsing failure, try the official HTTPS GKG archive for the current UTC quarter-hour and up to two previous intervals on 404 only. One archive per poll, maximum 10 MiB downloaded, 48 MiB expanded, one fixed member, no disk extraction. Match up to 20 distinct web titles for Nasdaq, Federal Reserve or semiconductor terms. English keyword matching approximates the DOC query and does not enforce the original language filter. Capture times indicate detection, not publication. Existing deduplication, untrusted headline handling and Qwen queue apply. A healthy primary poll including no matches puts GDELT GKG on standby. No historical gap reconstruction.

## Mobile Schwab reauthentication

Register exactly https://api.nasdaq.it.com/dashboard/schwab/callback with Schwab. Keep the loopback callback registered and configured for local operator recovery. Authentik remains independent. System Health → Reconnect Schwab starts from the paired account with a valid bearer session on the configured HTTPS origin. Use the same browser for the redirect. The latest attempt replaces previous attempts and expires after five minutes or earlier bearer expiry. The HTTPS callback consumes a browser-bound attempt, rechecks pairing, exchanges through schwab-py and redirects to a clean dashboard URL. Sign into the dashboard again to check fresh data. Never paste an OAuth callback URL, code, token or secret into support channels. The OAuth response query is sensitive. Keep access logging disabled and redact it at intermediaries.

The server stages the new token in memory and validates it before taking the lifecycle and request locks. Existing credentials are archived under exclusive ownership and durable recovery protection. The standard guarded client reloads on the next request. Cancellation or invalid grant leaves the old file untouched. Persistence failure may require recovery. No order route is added and existing execution restrictions remain in force.

## December 22–23 outage repair

The temporary recovery task shares the authenticated Schwab client and request lock. Requires a recent successful pair of broad snapshots after the outage, enabled research and free space. It only requests five-minute history for the already approved 160-symbol basket over December 22–23 2026, including extended hours. It stops after December 31 UTC. One attempt per symbol and at most one delayed retry for a failed or empty call. Keep live collection first near the slot boundary. No account, order or option-chain history calls.

price-recovery-dec22-23.sqlite records returned valid closed bars only in failed authentication slots and keeps the original live quote tables untouched. Complete December 22 regular grids can fill the existing historical sessions for the established ETFs. Only original five ETFs receive daily history. Do not infer index membership, fills, spreads, depth, options marks or prospective performance. December 23 regular-session reporting remains with the normal after-hours task. Reconnect logging uses fixed stage labels without URLs, codes, identifiers, cookies or exception details.

## Manual mobile Schwab reconnect

From System Health, select Manual Schwab Reconnect and use Open Schwab sign-in in a second tab. The SDK uses the original configured HTTPS loopback callback. Once authorized, a connection error on the phone is expected. Copy the complete loopback redirect from the browser address bar and paste only into the masked field on the original dashboard tab. Complete reconnect within five minutes. Avoid chat, screenshots, synced clipboards and saved passwords. Clear the clipboard afterward. Never enter a brokerage password in the dashboard.

The paired bearer, original origin, browser cookie, single-use state, strict loopback address and time bounds are required. The server never visits the submitted URL. It exchanges a reconstructed code and state through the existing SDK and protected persistence path. Manual and automatic grants cannot be interchanged. Starting another flow replaces any prior one. Closing the panel clears the field. An unused grant expires server-side. OAuth codes and POST bodies must stay out of logs. A pending Schwab modification can still prevent login. Verify market-data collection separately from successful token persistence.

## L.321–360 · QQQ futures study

See [historical futures replay](qqq-futures-history.md) for the bounded implementation and validation limits. Full nine-month intraday coverage, live model completion and evidence for promotion remain unverified.

## QQQ exit research

[Profit retention](qqq-exit-retention.md) adds a local after-hours comparison to Historical Replay. The initial archive is too small for walk-forward selection. Execution remains disabled.

## QQQ entry study

[Entry costs and payout checks](qqq-entry-profit.md) use the existing historical worker and paired Discovery stream. Low maintenance is still the default and live execution remains disabled.

## December 24, 2026 · L.361–580 initial implementation
Base 08668ab. [QQQ shadow research](qqq-shadow-lab.md) adds local after-hours replay and dated Decision Desk diagnostics. Preserve low maintenance, disabled live orders and existing data boundaries.

## L.361–580 follow-up
Base 2255b65. Daily single-spread simulation, doubled slippage, paired date blocks and shadow credit abstentions added. Qwen 14B remains advisory and low maintenance remains the default. No new market feeds or live order permission.

## L.581–820 first release
Base 36dc38d. See [QQQ event research](qqq-order-flow.md) for activation, data boundaries and experiments. Low maintenance and disabled live execution preserved.

## L.581–820 Alpaca recovery
Base f94f275. Verified historical QQQ SIP access at both ends of the March 25 to December 24, 2026 schedule. Compact incremental pagination handles dense windows. The after-hours worker continues independently of Qwen.

## Extended sessions
Base 418d780. Five-minute overnight basket and CME calendar futures coverage added. See [market sampling](qqq-order-flow.md#extended-market-sampling). Verify actual overnight receipts at the next open.

## Discovery chart
Paired read-only /dashboard/discovery-bars provides cached completed Schwab one-minute candles on scan start. Up to 1,500 bars within seven days. Scan-derived candles have no fabricated volume. The P/L inset reuses modeled scenarios, current midpoint and original selected entry. Missing contracts or previews are stale. No order or recommendation changes.

Discovery requests paired read-only minute history independently of the options stream. Last recorded prices are view-only on expiry. Without a successful history request, same-symbol cached bars within seven days or prior scan samples are needed. Cache is process-local.

Discovery now offers a pinned Calculations & Qwen dialog. See discovery-inspection.md for data boundaries and paper-only /NQ replay limitations. No changes to live execution, ranking weights or model cadence.

The first execution research increment follows 8217059. QQQ scheduled forecasts have their own after-hours research ledger and one-second sample worker on the existing subscriptions. Historical Replay presents matched exit costs and daily reviews separately from actual fills. See document 19 for scope, unresolved /NQ data availability and remaining validation. No promotion into live ranking or brokerage execution.

Automatic paper comparison is tracked in [document 20](20-automatic-paper.md). The isolated study uses scheduled QQQ and NDX PM data and owner-only reports. /NQ remains excluded pending contract and quote verification. Manual paper holdings and live execution remain separate.

The automatic paper experiment now separates inclusion, entry, exit trigger and exit fill. See document 20 for data limits and assumptions. Keep low maintenance and the live execution lock. First regular-session verification must distinguish zero eligible signals from missing stream coverage.

Qwen live Discovery comparisons and automatic paper reviews now use prior same-day execution evidence under the coverage gates in document 20. Verify actual model inputs after qualifying sessions accumulate. Keep the low-maintenance default and live execution lock.

L.1041–1120 adds QQQ flow-quality context, controlled paper comparisons and historical calibration. See document 21 for definitions and prospective checks. Prioritize low maintenance with Qwen 14B. Keep live execution disabled.

Paper orders includes the three-way QQQ comparison chart, period and strategy filters, matched net results, win rates and coverage gaps. See document 21 for denominator and pricing rules.

L.1121–1250 adds isolated managed QQQ comparisons, prior-session cautionary memory and shadow weighting. See document 22. Preserve the original paper and fixed-horizon ledgers. Verify actual decision freshness and quote coverage during regular hours.

Managed QQQ comparison memory now matches all three portfolios independently in Discovery and automatic paper reviews. Document 22 describes eligibility and the distinct-slot count. Verify actual inference after sufficient completed sessions.

Paper orders includes QQQ integration status with six response indicators and matching-group qualification deficits. See document 22. Actual response evidence requires completed prior sessions.

## Session archive · 2026-12-26

[Closing reports and Qwen performance](23-closing-reports.md) adds paired review trends and archived paper results. Prospective managed outcomes and next-session eligibility still need market-session evidence. Live execution remains disabled.

## Qwen desktop power controls · 2026-12-26

[Qwen power management](24-qwen-power.md) starts in Monitor only. Windows pairing, user activity veto, S3 and S4 recovery require physical verification. The earlier successful wake was from full shutdown per the operator. No live execution changes.

RDP guard follow-up · See [document 24](24-qwen-power.md). Windows task update required before physical verification.

[Bounded wake recovery](24-qwen-power.md) adds reachability checks, packet retries and agent plus inference verification. Keep automatic hibernation off until physical recovery is reliable.

[Discovery session prices](16-trading-platform-technical-reference.md#discovery-session-prices--december-2026) adds regular close, premarket and after-hours minute-bar readings above the chart. Paper and live execution controls unchanged.

[Optional portfolio safeguards](20-automatic-paper.md#portfolio-safeguards) · Five paper entry limits start disabled. Verify configured state separately from per-position rules. Live execution unchanged.

Discovery now separates NDXP index research and /NQ and /ES futures price views from equity options. See document 16 for limits and document 10 for tests. Live Schwab index results require signed-in verification.

[Opening checks](20-automatic-paper.md#opening-checks) · Align idle wakes with the scheduled open. Verify first stream and fallback timing after deployment.

[NDX chain recovery](20-automatic-paper.md#ndx-chain-recovery) · One bounded retry for transient status codes and per-scan diagnostics. Verify recovery on naturally occurring failures after deployment.

[QQQ recovery and automatic Holdings](20-automatic-paper.md#qqq-chain-recovery-and-automatic-holdings) · Bound retries to confirmed transient errors and keep comparisons separate from operational paper positions.

[NDX filters and closed paper fills](20-automatic-paper.md#ndx-filter-counts-and-closed-fills) · Per-stage diagnostics and same-day closed simulation history in Holdings.

[Scheduled NDX index price fallback](20-automatic-paper.md#scheduled-ndx-index-price-fallback) · A single read may verify the index independently of chain quote time.

## Compact dashboard · December 31, 2026

See [L.3001–3600 compact desk](25-compact-desk.md) for the tested release scope, limitations and verification steps.
