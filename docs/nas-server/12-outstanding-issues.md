# Outstanding issues

## Known Outstanding Issues and Limitations

At the current committed baseline:

- Database and API compatibility integration remains incomplete.
- E.7.4 working changes distinguish latest-cycle and historical evidence. Require consumer adoption and a separate maximum-age policy before live use.
- E.7.2 working changes address exact historical retrieval, duplicate attribution and SQLite expression depth. Review before acceptance.
- Legacy consumers reading only observed_value can still mistake retained observations for current values. An evaluated availability diagnostic does not verify its underlying financial checks.
- E.7.3 working changes enforce UTC for the five alert response timestamps. Review before acceptance. Later work includes oversized IDs and offsets, history length and memory limits, error documentation, Authentik test configuration isolation and concurrent read consistency. Benchmark repeated metrics on SQLite and PostgreSQL before proposing index changes.
- Same-day API implemented. Live session data and fill assumptions remain unverified.
- Standalone research implemented. Unlimited loss remains excluded from eligible results.
- Synthetic 0–7 DTE matrix passed. Live availability and empirical calibration remain outstanding.
- Live Schwab connectivity requires operational verification.
- Brokerage portfolio synchronization remains outstanding.
- Actual exercise, assignment, and settlement reconciliation remain outstanding.
- Historical options data availability remains unresolved.
- Statistical strategy validation remains outstanding.
- Probability-of-profit calibration remains outstanding.
- Expected-value calibration remains outstanding.
- Realistic execution validation remains outstanding.
- Live PostgreSQL runtime verification remains outstanding.
- Production database migration has not been authorized.
- Production API service remains inactive.
- Two dependency deprecation warnings remain.
- Production operational readiness remains incomplete.
- User-facing dashboard development remains outstanding.
- Paper trading remains outstanding.
- Live execution remains unauthorized.
- Existing project documentation requires reconstruction and reconciliation.

The known dependency warnings concern:

- `websockets.legacy` deprecation.
- Future `schwab-py` version 2 interface changes.

Do not unnecessarily modify validated dependencies merely to eliminate warnings.

Evaluate dependency upgrades through a separately bounded compatibility review.

## Infrastructure and historical review backlog

- Missing transcripts 0,6,14 and unavailable embedded pasted attachments.
- Verify full backup and restore, live storage health, network topology and greeter recovery.
- Review exposed historical credential and rotate if active.
- Schwab application submitted (74); live access/approval not established in archive.
- Audit existing scanner/ranking/filter interfaces before any new generator.
- Review quote freshness, retrieval vs source timestamps, expiration and multiplier compatibility, commission-adjusted outcomes, American assignment limitations.
- Portfolio position ingestion/persistence, market regime, calibrated prediction, historical option data, AI workflow, approval and dashboard require inventory and implementation as appropriate.
These are review items, not confirmed defects unless specifically documented.

Older market data/scanner review items are historical; the E.6 checkpoint supersedes prior implementation-status claims. Reconcile against source before treating a review item as an active defect. Verify the remote commit, cloud or local Codex environment, and documentation installation.

## Pre-UI limitations | December 13, 2026

- Validate broker field mapping, account entitlement, reconciliation and margin assumptions independently before relying on imported accounts. No automated synchronization.
- Historical universe coverage and forecast creation times remain unverified. An availability cutoff cannot establish survivorship-free input. Acquire independently timestamped chains, corporate actions and forecasts before statistical validation. No fitted calibration, profitability evidence, intratrade marks or fill guarantees. The short ITM endpoint exclusion cannot model intervening early assignment, exercise or settlement.
- Validate actual fee schedules, daily bar revisions, IV comparability and calendar coverage. External event feeds are absent. The regime heuristic needs independent evaluation.
- Local inference tested with fakes only. Verify server compatibility, latency and comparison usefulness separately. Model agreement with the default is not a quality score. No trade recommendation is approved. Production migration, PostgreSQL concurrency and operational validation remain separate.

## L.15 first slice

The initial read-only dashboard supersedes the earlier inventory note that UI development had not started. Replace manual development token entry with an approved Authentik browser flow before rollout. Review shared monitoring scope for multi-user use. Add owner-scoped portfolio analytics, Greeks, limits and stress views, server-derived expiration countdowns and configuration. Verify accessibility, mobile layouts and end-to-end identity integration. Current smoke coverage is synthetic Firefox only.

## L.15 risk follow-up

Archived risk, net Greeks, limit checks, fixed stress results, modeled countdowns and per-view discovery settings are now implemented. Outstanding work includes trusted mark and policy ingestion, explicit spread grouping, mixed assets, browser identity integration, mobile and accessibility verification. Review the illustrative scenarios and software budgets before operational use. The countdown depends on device clock accuracy.

Firefox simulated-width and programmatic focus checks now pass. Complete manual keyboard, assistive technology and physical mobile testing before rollout.

The initial local model connectivity gap is resolved for the synthetic GUI. All three income probes chose the default maximum-loss metric. Evaluate selection usefulness on varied cases independently. No live-data model access, authentication changes or production exposure were added.

## Schwab and paper execution

A single authorized underlying quote succeeded. The live option-chain contract, account entitlements, buying power, broker preview, margin, reconciliation, daily limits, kill switch and live execution remain unverified. Paper orders are standalone simulated verticals without portfolio clearance, cash accounting, spread grouping or position reconciliation. Repeated confirmations of one ticket are deduplicated. Distinct previews are independent. Review preview retention, concurrency and persistent paper storage before operational rollout. See document 17 for remaining gates.

## Dashboard Authentik registration

The browser flow is implemented. Authentik returned HTTP 400 Redirect URI Error for the development callback during initial verification. Register the exact strict callback described in document 16, confirm client type and complete an interactive sign-in test. No identity provider settings or client secrets were changed.

## Hosted follow-up

The HTTPS callback is accepted. Confirm the existing application tile launch URL, user policy and interactive login. The user service is enabled but lingering was off and the legacy inactive system unit was still enabled at deployment. Administrator action is needed for predictable unattended startup. Validate reboot, backup/restore, rollback, access controls and edge traffic limits before broader use.

## Discovery after hours

The December 13 SPY report was reproduced as a stale underlying observation during a scheduled closure. Live regular-session discovery still needs validation with fresh data. A scheduled opening does not guarantee a timely or entitled feed. The diagnostic check covered SPY only.

## L.26 Research coverage

Ranked snapshots are selective, may overlap and accumulate only during active Qwen-enabled Discovery. Changing filters affects sample coverage. No reconstructed history, settlement feed, guaranteed fills or exit fees. Results are exploratory. The 2,000-sample read limit is independent of retention. Plan storage monitoring and retention before sustained use. No automated deletion. Verify signed-in provider coverage separately.

## L.27 Ticket limits

The ticket has no brokerage buying-power preview, fee schedule, routing or submission. A selected trade must remain in the refreshed rankings to update. Live updates depend on feed availability. Scan prices and estimates are distinct from editable limit scenarios.

## L.28 Broker validation

Live balances and preview field coverage require owner pairing and verification. Trading entitlements and broker response coverage are unconfirmed. No order-specific margin assumption follows from the account-wide maintenance requirement. No closing commission or actual fill charge is known in advance.

## L.28.1 Account list restored

After the initial 401 the owner enabled both Schwab products. The approved retry succeeded and yielded masked account choices. Balance and draft preview coverage still require verification with a selected account.

## L.30

Verify paired read-only monitoring after owner selection. Charts and alerts start with observations and reset on process restart or account change. Related positions are not reconstructed into spreads. A numeric 60-second fill forecast requires separately authorized representative order outcomes including unfilled orders and out-of-sample calibration. No execution history requested.

## L.31

Execution scenarios require explicit user assumptions. Fill rates have no empirical calibration. Time-to-target uses calendar intervals including non-trading hours. No intrastep crossings, early assignment, dynamic volatility or exit liquidity simulation. Snapshots without valuation context require live scan details.

## L.32 / L.33

Verify the first regular-session QQQ retrieval and follow-up in the collector panel. Credentials, network, fresh contracts and shared discovery capacity determine coverage. The disk guard pauses collection without automatic deletion. Archive scope is limited to the requested strike window and quality-filtered observations. Samples overlap and are selected by research ranking. Future work needs independent held-out expiration outcomes, costs, discrete dividend schedules, term rates and model calibration. CRR is an offline comparison with no assignment forecast. The review-only confirmation prototype lacks broker submission, durable idempotency, reconciliation and a user interface. No live route has been released.

## L.34–L.41 limitations

Research rollout only. Verify session coverage, private inference, rate and dividend assumptions, holdouts and prospective error before changing production rankings. IV and jump stresses are uncalibrated. There is no event calendar feed or verified empirical fill cohort. Exposure to early exercise and missing settlement labels remain open. SVI fits may be sparse, HAR and GARCH require long uninterrupted collection. Blending price marks cannot establish the real-world probability of a profitable exit. No trade execution.

## L.51 validation gaps

Confirm actual session sampler, local inference and subsequent marks after sufficient collector history. Synthetic inference tests establish connectivity and response shape only. The two concurrent request test does not establish sustained capacity. Background jobs may miss a window if the model, credentials, market data or host are unavailable. Single-model reviewers can share biases. Public ticker headlines are incomplete, and regime inference is limited to short-window movement. No weight training, realized trading results or automatic order generation.

### L.52–L.67 follow-up

- Validate live regular-session alignment and actual archive coverage after enough trading days. A four-instrument basket is a limited breadth proxy. Calendar entries and headlines do not contain full release documents.
- No remote hardware agent, semantic embedding service, 30B validation, unrestricted chat, generated strategy code or automatic model promotion. Same-model perspectives can agree for the wrong reasons.
- Verify selected-account history only on owner demand. A 30-day broker response can omit realized P/L or be truncated. No lot reconstruction, position matching or extrapolation. Stress requires fresh supported marks and verified standard option terms. Missing metadata suppresses the total. European zero-rate shocks omit assignment, dividends, slippage and changing skew.
- Monitor local file growth. Current read windows are bounded but historical storage has no automatic purge.

### 2026-12-14 · Paper holdings boundaries

No automatic import of thinkorswim trades. Paper holdings are saved entry receipts with optional fresh indicative exit marks. The simulator has no automatic settlement, closing or GTC queue. Exact paper grouping comes from the recorded strategy and both contracts. Open broker positions without execution linkage are shown as possible spreads only for two opposite equal quantities of the same root, right and expiry with distinct strikes and complete inventory. This inference cannot establish original trade intent. Review the legs individually. Discovery history is limited to the active scan and clears when stopped or replaced.

### Unattended collection coverage · 2026-12-14

At 15:40 UTC, 12 of 15 QQQ discovery attempts had payloads. Two returned 502 and one returned 503. The archived status alone cannot distinguish the specific 503 cause. Rejected slots remain gaps. Do not substitute stale quotes or infer a successful observation from a scheduled attempt.

### Backfill limitations · 2026-12-14

Historical reviews are deliberately excluded from prospective scoring, live alerts, tickets and order decisions. Missing quotes, rejected collections, unsaved refreshes, historical account state, prior market depth and news cannot be reconstructed from the saved ranking metrics. Discovery sampling is throttled to one per minute per symbol or once per 30 minutes for stale previews, with exceptions for freshness transitions. Backfill does not recreate expired pre-open or other calendar brief windows. A busy model can delay catch-up. Monitor disk growth and invalid archive counts.

### L.68 · Evidence limitations

Validate coverage on an approved archive before interpreting any results. Review-only QQQ marks do not label Discovery snapshots without a matching original-leg record. Repeated exposures can dominate a per-review average. Historical model and prompt provenance may be incomplete and must be labeled unknown unless independently recoverable. Keep these comparisons out of prospective performance, alerts, prompts and ranking until the roadmap gates are met.

### L.69–L.74 · Validation still required

The independent shadow method measures short-horizon mark movement using the archive's existing modeled transaction costs. No fill assumption, implied expiry label, model weight update, or automatic promotion. Sparse regimes may remain unmatched. Repeated contracts across groups and correlated sessions limit inference. No peer signal or external news is reconstructed for this comparison. An inconclusive estimate must stay inconclusive. Prospective performance requires new sessions. The 60-session analytic window does not delete underlying history. Monitor disk growth before setting any retention policy. No automatic cleanup of archived trades or research.

### Paper execution limitations

A displayed bid and ask with sufficient size on both legs is a conservative simulation. It cannot reconstruct package liquidity or reproduce a broker's fill timing or price improvement. There is no order queue priority, partial fill, reservation across concurrent streams, exchange routing or account reconciliation. Scans may omit original contracts. Day orders beyond the first eight outstanding for a ticker may require manual checks. No unattended broker polling is added. User-reported manual copies do not credit model success.

### L.98 · Prospective validation required

Verify the first scheduled qualified forecast, local Qwen response and matching Schwab daily bar during the next eligible session. A daily candle is a reference close, not an official settlement or fill. Revisions and corporate actions require separate reconciliation. The above/below model assumes continuous prices. Scoring below uses strict inequality. A tie is not a below event. Touch estimates are model paths, not validated prints. Missing 0DTE IV requires at least six consecutive returns with positive variation. Estimated VWAP uses changes in reported volume and sampled spot, not a trade tape. Gamma is unsigned, displayed size is not signed flow, and peer movement is a simple mean. Strike coverage depends on the existing chain window.

No evidence of predictive advantage yet. Measure performance on unseen sessions, across regimes and time buckets, with session-clustered uncertainty and a frozen holdout before considering any promotion. Calibration rows overlap. The fixed GARCH coefficients, diffusion, IV time scaling and regularization are research assumptions. News is limited to available recent archived review headlines. Historical data are not used to invent prior live predictions.

### Decision Desk research limits

The shadow comparison is conditional on shortlisted candidates. It cannot recover candidates excluded upstream. Unknown flow, missing carry, weak liquidity, insufficient validation or unresolved cost estimates can all force abstention. The surface is fitted over available support and an unsuccessful fit falls back to individual IV for diagnostics. The tree and sensitivity calculations have different exercise and dividend assumptions. Terminal scenarios are risk-neutral stresses. No claim of calibrated real-world profitability is supported. The discrete dividend heuristic does not forecast actual assignment.

The execution study is a coarse per-strategy full-fill cohort with a Wilson interval after 100 resolved observations per horizon. Early cancellations are censored, which can bias results. The adjusted scenario assumes no return on a miss and ignores selection effects, partial fills and opportunity cost. Paper durations start at preview, not exchange acceptance. Missing or malformed optional files must never be interpreted as successful market observations.

Portfolio scenarios require current monitored inventory, supported QQQ contracts and adequate history for any included peer equities. They exclude unsupported positions rather than silently treating those positions as flat. Quantity comparisons test a hypothetical ES budget only. The roll comparison requires a possible matched vertical, considers later expirations already on the shortlist and excludes closing commissions. Existing deterioration alerts remain advisory.

Score comparisons by session with repeated snapshots clustered. Evaluate a frozen future holdout, coverage, turnover, fill bias and distinct stressed regimes before considering any use in live ranking. No additional data providers, external broker collection or restart are implied by this development checkpoint.

### L.160 · Pending forward validation

Before deployment, 143 retained QQQ frames lacked spot_time. Never manufacture this timestamp or count replay as prospective observation. Verify fresh captures, daily-bar settlement, committee review and delayed target coverage after regular sessions. Quotes do not identify queue position or actual fills. Sub-15-second effects are simulations. Fixed volatility, constant widths, capped windows and immediate entry limit interpretation. Missing or gapped replay remains unscored. No automatic promotion. Optional external carry, expanded breadth and broker fill inputs remain unconfigured.

### L.176 · Evidence boundaries

At 09:50 Eastern on Dec 16, five QQQ scans covered 125 observations and 69 distinct strategy/contract sets. Only 73 of the first 100 due had a subsequent five-minute midpoint. 27 were absent from the next filtered chain. Preserve missing marks as unknown. The archive cannot support verified fills, a complete path per candidate, or full virtual trading for every symbol. Current scoring covers eligible same-day Decision Desk rows, including unselected candidates. Entry windows assume unchanged market inputs and do not project a future probability threshold. Realized profits, assignment, exercise and queue priority are outside these approximations. Validate close availability and later coverage before relying on calibration. No automatic promotion or model retraining.

### Paper simulation boundaries · 2026-12-16

The old generic preview message did not retain a cause per attempt. Do not infer why a particular historical preview failed. In an isolated archive replay some pairs remained ineligible before ranking. Market simulation uses displayed prices and size with no actual execution, queue priority or slippage model. Unavailable quotes remain unavailable. Manual Schwab copies represent reported executions only, without a broker cross-check or performance credit.

### Historical review limits

A replay cannot recreate an unrecorded scan or recover a missing source forecast. It produces a new interpretation using the configured research model. Lost network responses can cause a second inference request, but only one completion is retained per source slot. Long outages may take time to drain. The original live review fields remain blank when live inference was unavailable.

### Manual outcomes · 2026-12-16

Only explicitly reported maximum outcomes are covered. Partial exits, actual fees, assignments and broker-confirmed realized P/L remain unresolved. There is no self-service settlement action. Fills totals are page-specific and exclude the separate account expiry history.

### Retrospective limitations

Two reported outcomes cannot calibrate probabilities. Pre-close samples miss intervening prices, execution timing and closing prints. Review publication requires human validation. No automatic ingestion of additional case prose or inference of causal market events. Confirm the paired live contextual display in a future regular session.

### QQQ risk checks

Reversal thresholds and ordinal model support are advisory heuristics pending prospective validation. Historical groups use modeled settlement, not realized transactions. History is bounded to the latest 4,680 archived frames and 117,000 prior outcome rows. Early samples and missing quotes give incomplete coverage. Holdings intervals are correlated and reset with in-memory charts. No prospective accuracy gain is claimed. Validate latency and contextual response on a fresh regular-session scan.

### Public news limitations

GDELT timed out from NASDAQ during development. Its adapter retries independently. News is sampled, not a low-latency wire. Source gaps, polling delays, the limited issuer set, delayed weights, title-only classifications and overlapping stories constrain interpretation. Calendar coverage is BEA/BLS only. No historical article reconstruction or broker requests are used. Overnight classifications with no matching regular-session observations are unscored. Monitor local archive growth and verify prospective matches and exposure warnings during a live session.

### Historical research limitations

Nine months is the request horizon, subject to Schwab coverage. No fabricated quotes, implied volatility histories, historical news vintages or paid subscriptions. Some dates can be missing across symbols and cross-market results must use matched coverage. Retrospective thresholds are not listed strikes. Close direction and touch rates are not realized profits. Timing experiments omit premiums and cannot establish an ideal entry by themselves. Review signal stability across independent periods, transaction costs, model selection and missingness before any prospective experiment. Coverage, real historical scores and archive size can be inspected in Research → Historical Replay.

## Economic shadow limitations

- Refresh the dated constituent roster before December 21, 2026. Newly added symbols require separate approval. Beyond the configured dates omit constituent signals. Confirm effective dates, corporate actions, historical index weights and delisted coverage independently.
- BLS observations are reference months, not original release timestamps. Historical vintage data, GDP, PCE, scheduled release surprises and broader policy evidence remain future work. Treasury and volatility values are lagged historical reconstructions.
- Verify daily date coverage and splits before relying on long-run correlations. Daily histories append from the last stored date. Older gaps require a separate repair. Quote availability, incomplete volume grids and listing dates constrain coverage. Sector baskets may be sparse.
- Matched historical comparisons are exploratory. No causal interpretation, prospective qualification, options profit estimate, new execution path or automatic ranking promotion. Retain low maintenance as default.

## December 18 GDELT connectivity

The primary timeout was previously recorded in 4bdd321. DNS matched the public resolver. HTTPS to the DOC service was unreliable before TLS while the GKG host responded. No OPNsense block was confirmed. Investigate gateway filter logs for traffic from NASDAQ to api.gdeltproject.org on TCP 443 if attribution is needed. The separate GKG fallback is a sampled source with occasional gaps and additional download volume.

Mobile reconnect requires the exact production callback to be approved by Schwab and a real paired login to validate end-to-end. One in-memory authorization attempt is supported by the single-worker deployment. Restarts invalidate outstanding attempts. Browser success is not evidence of fresh quotes or account permissions. Check scheduled samples and historical gaps separately.

## L.321–360 · QQQ futures study

See [historical futures replay](qqq-futures-history.md) for the bounded implementation and validation limits. Full nine-month intraday coverage, live model completion and evidence for promotion remain unverified.

## Exit study coverage

Entry-day gaps can hide target hits. Inspect the separate no-gap results, incomplete longer-dated settlements and short assignment exclusions before interpreting the averages. No order controls or recommendation defaults depend on these results.

## Entry evidence

The initial eight dates do not qualify any historical veto. Confirm Qwen's live use of the new fields when the local model and market are available. The research comparison does not represent independent or concurrently funded trades.

## L.361–580
Verify the pending Qwen audit after host recovery, first prospective full-session anchors and eventual settled paired outcomes. The reconstructed results do not justify promotion. Missing tape, dealer direction and advanced model experiments remain documented in [shadow research](qqq-shadow-lab.md).

L.361–580 follow-up implements boosted residual trees and excess-tail fitting. Verify real Qwen audit recovery and forward settled comparisons. Acquire sufficient prospective observations before judging profitability. Minute counts cannot support event-level arrival modeling.

## L.581–820
Verify Basic SIP access after private setup and actual Schwab market-hours entitlement. Measure classification coverage, Qwen audit recovery and independent net outcomes. No verified full-depth historical options or signed CME tape. Equity estimates cannot clear signed contract requirements.

Alpaca authentication and both boundary dates verified. Completion of all scheduled windows, Qwen reviews and market-hours Schwab entitlement remain separate checks. The updated per-feed window cap is 600,000 events. Larger windows remain incomplete.

Confirm overnight Schwab API availability per symbol and futures root after the scheduled holiday closure. Keep stale or missing quotes excluded regardless of platform overnight trading eligibility.

Verify historical candle availability during authenticated Discovery. Live scan bars are sampled and cannot reproduce every intraminute high or low. P/L scenarios omit closing costs and slippage.

Execution evidence needs observed regular-session update coverage and latency, more independent trading sessions, and a verified futures-option instrument source. Existing /NQ futures prices cannot substitute for bid/ask quotes on both spread legs. The paper research module must stay isolated from any account or order paths.
