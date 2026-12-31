# Master development roadmap

## Remaining L.10.8 Development

### E.7 — Database and API Compatibility

Current active development boundary.

Proposed development sequence:

#### E.7.1 — Database and API Contract Audit

Audit accepted. The read-only review covered the following areas.

- Alert API routes.
- Alert response schemas.
- Lifecycle services.
- Lifecycle repositories.
- Historical observation repositories.
- Monitoring snapshot repositories.
- Alert change repositories.
- Database models.
- Database timestamp types.
- Monitoring completeness models.
- Monitoring orchestration.
- Expiration alert generation.
- Authentication dependencies.
- Existing API tests.
- Existing OpenAPI contracts.
- Pagination behavior.
- Query performance.

#### E.7.2 — Exact Alert Identity and Historical Observation Retrieval

Bounded development authorized. Working changes await review. Verify the following requirements.

- Portfolio-level identities.
- Underlying-level identities.
- Position-level identities.
- Exact position identifiers.
- Historical observation provenance.
- Duplicate and ambiguous observation rejection.
- Verified lifecycle observations.

#### E.7.3 — UTC Timestamp Serialization and Response Integrity

Working changes await review. Preserve the following guarantees.

- UTC normalization.
- Microsecond preservation.
- Consistent serialization.
- Accurate observation timestamps.
- Lifecycle timestamp integrity.
- Backward-compatible API behavior.

#### E.7.4 — Monitoring Completeness and Observation Freshness

Integrated in the NASDAQ working tree for review. See the [observation contract](16-trading-platform-technical-reference.md). Distinguish the following cases.

- Latest monitoring cycle.
- Latest verified observation.
- Historical observations.
- Current evaluation availability.
- Unavailable financial evaluations.
- Explicit clearance evidence.
- Unverified or incomplete observations.

Do not present retained historical values as fresh financial measurements.

#### E.7.5 — Expiration Alert API Compatibility

Expose and validate:

- Expiration proximity.
- Imminent expiration.
- Expiration reconciliation requirements.
- Expiration timing unavailability.
- Position-scoped expiration alerts.

#### E.7.6 — Authentication, Pagination and Backward Compatibility

Preserve:

- Authentik authentication.
- Existing API protection.
- Existing endpoint functionality.
- Deterministic pagination.
- Resource limits.
- Appropriate error responses.

#### E.7.7 — Database Query Performance and Resource Limits

Evaluate:

- Query counts.
- Historical observation retrieval.
- Large lifecycle inventories.
- Pagination efficiency.
- Composite identity matching.
- Database parameter limits.
- Memory consumption.
- SQLite behavior.
- PostgreSQL compatibility.

#### E.7.8 — Permanent API Integration Regression

Develop permanent regression coverage for confirmed API requirements.

#### E.7.9 — Integrated Acceptance Validation

Perform:

- Targeted regression.
- Full platform regression.
- Performance validation.
- Migration graph validation.
- Dependency validation.
- Source integrity validation.
- Git working-tree review.

The E.7 subdivision is provisional. Refine it based on confirmed source findings rather than assuming every proposed phase requires implementation.

### E.8 — Integrated Portfolio and Risk Validation

Validate the complete portfolio, expiration, risk, monitoring, persistence, and API architecture.

### F — Zero-DTE Opportunity Discovery API

Complete same-day opportunity discovery through the authenticated API.

Correct any remaining minimum-DTE restrictions that prevent valid 0DTE requests.

Preserve market-session and remaining-time safeguards.

### G — Standalone Options Opportunity Discovery

Implement opportunity discovery and ranking for:

- Long calls.
- Long puts.
- Short calls.
- Short puts.

Preserve the existing vertical spread architecture.

Implement appropriate standalone economics, probability, risk, liquidity, and ranking policies.

### H — Comprehensive 0–7 DTE Regression

Validate all eight strategies across:

- DTE 0 through 7.
- Longer-duration compatibility.
- Intraday valuation.
- Expiration boundaries.
- Market holidays.
- Early closures.
- DST transitions.
- Numerical extremes.
- Financial data failures.
- Risk monitoring.
- API serialization.
- Resource limits.

### I — Final L.10.8 Acceptance

Complete the consolidated architecture review, permanent regression validation, documentation checkpoint, and explicitly authorized Git commit.

## Proposed Longer-Term Development Roadmap

The following milestone numbering is provisional and must be reconciled with the original master project roadmap.

### L.11 — Brokerage and Portfolio Management

- Schwab account integration.
- Account balance retrieval.
- Broker-reported buying power.
- Brokerage position retrieval.
- Position normalization.
- Persistent portfolio holdings.
- Transaction history.
- Realized and unrealized P&L.
- Brokerage margin requirements.
- Position synchronization.
- Exercise reconciliation.
- Assignment reconciliation.
- Expiration and settlement reconciliation.
- Corporate action handling.
- Portfolio-aware opportunity selection.

### L.12 — Historical Data and Statistical Validation

- Historical options chains.
- Historical bid/ask data.
- Intraday historical options data.
- Historical implied volatility.
- Realistic execution modeling.
- Slippage modeling.
- Commission and fee validation.
- Early assignment and exercise modeling.
- Backtesting.
- Walk-forward testing.
- Out-of-sample validation.
- Probability-of-profit calibration.
- Expected-value calibration.
- Drawdown analysis.
- Tail-risk analysis.
- Market regime performance.
- Look-ahead and survivorship bias prevention.

Historical options data availability may require an additional provider or paid subscription.

Passing software tests must not be interpreted as evidence of trading profitability.

### L.13 — Market Intelligence

- Market regime classification.
- Realized volatility.
- Implied volatility rank and percentile.
- Volatility skew.
- Volatility term structure.
- Economic calendar.
- Earnings calendar.
- Technical indicators.
- Intraday market conditions.
- Market liquidity.
- Correlation analysis.
- Event-risk assessment.

### L.14 — AI-Assisted Trading Intelligence

Integrate the existing local LLM infrastructure with deterministic financial analytics.

Develop:

- Structured AI response schemas.
- Financial evidence attribution.
- Market context analysis.
- Opportunity explanations.
- Strategy comparison.
- Recommendation persistence.
- Hallucination safeguards.
- Model evaluation.
- Inference timeouts.
- Deterministic fallback behavior.
- Final deterministic risk gates.

The LLM must never override a failed financial risk check.

### L.15 — Authenticated Web Application and Dashboard

Develop a usable interface providing:

- Opportunity discovery.
- Ranked opportunities.
- Individual trade analysis.
- Portfolio holdings.
- Portfolio Greeks.
- Risk exposure.
- Stress testing.
- Risk limits.
- Alert monitoring.
- Alert history.
- Expiration countdowns.
- AI assessments.
- Historical performance.
- Configuration.
- System health.
- Data freshness and availability indicators.

### L.16 — Production Operations and Security

- Background market data services.
- Scheduled portfolio monitoring.
- Market-session-aware scheduling.
- Production database deployment.
- PostgreSQL runtime validation.
- Database concurrency validation.
- Backup procedures.
- Restore testing.
- Service recovery.
- Structured logging.
- Health monitoring.
- Resource monitoring.
- Notifications.
- Secret management.
- Authorization review.
- API rate limiting.
- Deployment procedures.
- Rollback procedures.
- Security review.

Review host memory and swap usage before enabling continuous production workloads.

### L.17 — Live Observation-Only Operation

Operate the platform against live market data without submitting orders.

Validate:

- Live Schwab connectivity.
- Brokerage portfolio synchronization.
- Live opportunity discovery.
- Financial data quality.
- Recommendation history.
- Hypothetical fills.
- Forward performance.
- Probability calibration.
- Monitoring during actual market sessions.
- 0DTE expiration behavior.
- OAuth recovery.
- Market data outage handling.
- Operational recovery.
- Notification delivery.

### L.18 — Paper Trading and Simulated Execution

- Order construction.
- Multi-leg order validation.
- Simulated order submission.
- Realistic fill simulation.
- Partial fills.
- Order cancellation.
- Order replacement.
- Duplicate-order prevention.
- Position reconciliation.
- Execution audit history.
- Emergency shutdown.
- Portfolio risk revalidation.

Do not assume all simulated orders fill at theoretical midpoint prices.

### L.19 — Separately Authorized Live Order Execution

Only develop and enable live execution after explicit authorization and sufficient operational and statistical validation.

Required safeguards include:

- Broker order preview.
- Broker buying-power verification.
- Final quote freshness validation.
- Order quantity restrictions.
- Exposure limits.
- Separate uncovered-option permissions.
- Daily loss limits.
- Duplicate submission protection.
- Order-state reconciliation.
- Execution audit history.
- Emergency kill switch.
- Automatic suspension during critical dependency failures.
- Human approval during initial live execution.

Fully autonomous trading is optional and requires separate consideration and authorization.

## Practical Platform Readiness Objectives

Do not treat full autonomous trading as a prerequisite for useful operation.

Progressively establish the following readiness levels:

1. Development analytics.
2. Manual financial research assistant.
3. Daily observation and portfolio monitoring.
4. Statistically validated trading decision support.
5. Human-approved live execution.
6. Optional autonomous execution.

The current platform has reached the development analytics stage.

The next practical target is a reliable manual research assistant, followed by observation-only portfolio monitoring.

Prioritize obtaining useful, safe functionality without prematurely enabling real-money execution.

Earlier roadmap proposal (historical)

# Master development roadmap
Recommended order (new organizational proposal): 1. Read-only repository and deployment inventory. 2. Audit existing scanner, filters and ranking; add missing integration rather than duplicate. 3. End-to-end mocked provider-to-ranked-candidate workflow and authenticated API. 4. Position ingestion and persistence integrated with monitoring. 5. Historical options data and realistic simulation, calibration and outcome logging. 6. Market context and LLM structured assessment with deterministic risk gates. 7. Dashboard and human approval audit trail. 8. Live Schwab verification after approval; observation-only operation first. 9. Separately authorized execution design if desired. 10. Hardware migration after benchmarks. Infrastructure backup/security verification can proceed independently.

## Development sequencing | December 13, 2026

L.11–14 have a read-only software path for synthetic and imported observations. Document 12 tracks outstanding validation and modeling work. L.15 can begin against these contracts with test fixtures. Start with authenticated navigation, discovery and detail views, explicit freshness, access failures and unavailable data. Then add holdings and risk, alert history and expiry, contextual research, configuration and health. Keep brokerage execution and production deployment outside this UI work.

### L.15 in progress

The first dashboard slice covers discovery and detail, archived positions, alert history, research and process health. Next, surface owner-scoped portfolio risk and server-derived timing with explicit unavailable states. See document 12 for remaining work.

### L.15 risk and settings

Owner-scoped risk reports and timing are available from imported snapshots. Discovery includes transient scan controls. The next UI work includes integrated browser authentication and responsive accessibility verification. No operational rollout is implied.

### L.15 / L.18 development slice

Ticker lookup, vertical paper review, simulated fill-or-kill confirmation and receipt history are available for development. This does not complete L.18 or activate L.19. See documents 12 and 16.

## L.26 Research

Market Intelligence, Qwen Decision History, Strategy Backtesting and Model Performance use the hosted read-only order boundary. Future research can expand independent follow-up pricing and out-of-sample evaluation. No live execution milestone is enabled.

## L.27 Discovery order input

Implemented a draft-only order window with live quote matching and scenario estimates. Brokerage access and execution remain separate and disabled.

## L.28 Ticket projections

Owner-scoped balance and non-executing preview integration implemented. Confirm coverage after pairing. Execution remains disabled.

## L.30

Implemented server Holdings monitoring, private reviews, paired charts, persistent masked choice, exit alerts, square section dividers and a qualitative full-fill outlook. Future work includes validation against execution outcomes subject to authorization.

## L.31

Implemented draft valuation, terminal payoff probabilities, target timing, distribution, execution sensitivity and a separate scan-bound Qwen comparison. Empirical calibration remains future work.

## L.32 onward

L.32 initial unattended collection and five-minute comparisons implemented. L.33 initial American CRR price benchmark implemented. Next validate coverage and introduce rate/dividend inputs, exercise-boundary checks and independent expiry labels. L.34–41 remain planned for surface fitting, exit simulation, realized volatility, stochastic volatility, jumps, execution calibration, empirical ensembles and Qwen presentation. Require walk-forward holdouts and review before promoting any challenger. Live submission remains a separate review track.

## L.34–L.41 research implementation

Implemented sampled SVI slices, session-aware managed paths, HAR/GARCH estimators, Heston/Merton/Bates stresses, liquidity diagnostics and offline fill analysis, forward-scored price ensemble, and Model Lab with Qwen-assisted comparison. See documents 12 and 16 for calibration gaps. Promotion to Discovery or Holdings remains subject to prospective tests and review.

## L.42–51 research release

Added transport measurements, per-opportunity comparisons, independent risk prompts, veto-constrained consolidation, private research memory, prospective midpoint comparisons, scheduled background jobs, regime and headline classification, holdings trend assessments and AI Research. Next measure session reliability, outcome coverage and comparative error before any ranking change.

### L.52–L.67 · First read-only implementation on Qwen3-14B

| Milestones | Delivered boundary |
| --- | --- |
| L.52–53 | Priority queue, local NVIDIA instrumentation when available, separate configurable research model on the existing host |
| L.54–55 | Persistent SQLite sparse TF-IDF vectors and a question panel with follow-up context and source selection |
| L.56–58 | Macro, liquidity and contrarian reviews using one model, constrained hypothesis selection from six fixed filters, session holdouts and paired comparisons |
| L.59–60 | Four-symbol breadth and correlations, official release titles and BLS schedule ingestion |
| L.61–63 | Instantaneous monitored portfolio shocks, per-leg recovery amounts and explicitly requested selected-account transaction review |
| L.64–65 | Benchmark the existing adaptive blend on complete sessions and persist overnight committee, filter and citation results |
| L.66–67 | Research → Operations dashboard, citation regression cases and statistical gates for manual review |

Future work includes independently measured remote GPU utilization, a second-model comparison, richer document extraction and prospective validation. No upgrade or automatic promotion authorized.

### Discovery usability · 2026-12-14

Added within-scan pinning and reranking, threshold probabilities for worthless expiry and maximum profit, a confirmed paper-only vertical ticket and expandable grouped positions. Further work could add explicit external execution linkage, historical simulation exits and model comparison across snapshots with synchronized market marks.

### Discovery display follow-up · 2026-12-14

Independent scroll areas, retrieval time and request-slot utilization implemented. Future observability could record sanitized per-slot rejection categories and direct model-host hardware telemetry.

### Qwen recovery · 2026-12-14

Delivered durable missing-review detection and retrospective analysis for saved QQQ forecasts, quarter-hour regimes and archived owner Discovery samples. Further work could add pagination for older replay results and archived point-in-time context where available.

### L.68–L.74 · Qwen evidence and ranking roadmap

Use the current 14B model and existing local QQQ archives. No additional market subscriptions, model training, execution changes or automatic promotion. Each milestone depends on acceptance of the preceding evidence.

1. **L.68 — Outcome linkage.** Read-only retrospective report. Match a completed QQQ review to frozen candidates and the next five-minute original-leg marks. Compare paired midpoint P/L against original rank one. Count gaps, invalid records and abstentions separately. Require deterministic replay, no writes and no contamination of prospective metrics.
2. **L.69 — Strategy memory.** Version the dataset by model, prompt, strategy and DTE. Add all-candidate coverage, distinct sessions, repeat-position clustering and matched comparisons. Keep retrospective, prospective and actual fills separate. Validate idempotent rebuilding and owner isolation. Add longer horizons only with verified contract continuity and expiry data.
3. **L.70 — Regime matching.** Reconstruct only information available at decision time. Match volatility, trend, liquidity and session phase using prior sessions. Test time cutoffs, stale data and missing peers. Return no adjustment for sparse evidence.
4. **L.71 — Calibration.** Define targets separately for positive five-minute marks, expiry profitability and worthless expiry. Require corresponding labels. Freeze training windows and evaluate chronologically with purged overlapping outcomes, reliability bins, Brier scores and session-level uncertainty versus unadjusted forecasts.
5. **L.72 — Shadow reranking.** Predeclare minimum independent sessions, coverage, risk limits and improvement criteria before holdout testing. Compare original, Qwen and bounded challenger ranks on identical eligible candidates after costs. Require prospective out-of-sample evidence and explicit review before any live influence. Preserve deterministic gates and instant fallback.
6. **L.73 — Overnight preparation.** Idempotent session-close summaries and pre-open snapshots on the existing worker, with cutoff, version, completeness and retry status. Test holidays, early closes, DST, outages and restart recovery. Expire stale snapshots.
7. **L.74 — Dashboard attribution.** Show sample coverage, original and shadow ranks, reasons, uncertainty and abstentions in Research and Discovery. Validate owner scope, mobile layout and unchanged order restrictions. Keep live promotion a separate decision.

### L.69–L.74 implementation · shadow only

The comparison worker uses the versioned qqq-5m-v1 method. It never changes Discovery ordering, recommendations, eligibility, ticket inputs, alerts or live trading. Decisions about promotion require a separate review.

- L.69 persists compact candidate and original-leg outcome records beside the archive. It reports timely and retrospective Qwen decisions separately by recorded model, prompt version, pricing model, strategy, expiry bucket and regime. Older prompt versions remain unknown.
- L.70 matches on New York session phase, 15-minute underlying direction (±0.1% neutral band), root sum of squared five-minute returns (0.3% threshold), spread and displayed size (combined spread at most 0.10 and minimum size at least five), strategy and DTE (0, 1–7, 8–30, 31–60). Missing contiguous history prevents matching. Peer observations are outside v1.
- L.71 scores the positive five-minute midpoint outcome after modeled commission, using session-weighted prior rates shrunk toward 50% with four pseudo-sessions. Reliability bands are 20 percentage points. Compare held-forward Brier score against 0.25 for a constant 50% estimate. Expiry and worthless-expiry calibration require verified settlement labels. Existing expiry probabilities are unchanged.
- L.72 admits only groups with at least 20 observed sessions and 80% matched coverage. A one-place adjacent swap requires a higher positive rate, no greater modeled maximum loss and a lower two-standard-error return bound above zero and above the neighbor's upper bound. The heuristic is exploratory. Errors describe variation in session means. They are not a statistical guarantee.
- L.73 prepares a close snapshot after five minutes and a new pre-open snapshot within an hour of the next opening. A missed pre-open run can recover during that session using only earlier days. No forecast is inserted for an elapsed five-minute window.
- L.74 shows the separate QQQ study inside Discovery and the expanded evidence in AI Research. Authorization uses the existing paired owner. Session readiness is independent of sign-in.

Before any proposal to promote, require a locked prospective holdout of at least 30 distinct affected sessions, 80% paired coverage, positive paired daily improvement exceeding twice its session standard error against both rank one and timely Qwen, Brier below 0.25, separate stressed cost and liquidity review and unchanged risk gates. Define affected sessions by actual changed picks. Review serial dependence, selection bias and an additional unseen period independently. The dashboard's rolling aggregates alone cannot authorize promotion.

### L.75–L.83 · Dashboard workstation

- L.75–76 use a dark surface, high contrast labels, aligned numeric values, red accents, a persistent desktop command bar and grouped History and Research navigation.
- L.77 links one desktop Discovery selection to a separate inspector. Narrow layouts expand in the ranking table. Retention uses the existing contract and pinned-pick logic.
- L.78 pairs the grouped Schwab book with a single leg's Overview, Charts, Analysis and Metrics. Chart ranges filter existing observations. Paper records stay in their own section.
- L.79 separates quote, entry and paper action areas within the existing ticket and keeps the Schwab, Legs, Risk & fees and Forecast pages.
- L.80 keeps Qwen explanations beside the selected opportunity and adds section controls to AI Research.
- L.81 applies shared table, alert, heading and panel treatments to history, notifications and risk views.
- L.82 adds local layout controls for text, row spacing, panel widths and ranking height.
- L.83 covers responsive Firefox regressions, isolated suite and release verification. No trading, inference, collection or database changes.

### L.84–L.98 · QQQ strike research

- L.84–85 record prospective regular-close forecasts alongside the existing five-minute archive. Add the selected spot observation time and optional cumulative QQQ share volume. Use a separate local research ledger and Schwab daily prices.
- L.86–88 estimate a continuous log-price distribution using near-money same-day IV and a fixed-parameter GARCH proxy. Simulate 8,192 seeded Brownian bridge extrema for remaining-session touch probabilities.
- L.89–91 measure momentum, sampled interval VWAP, peak option volume and unsigned gamma, displayed size imbalance, peer returns and regime. Unknown inputs stay unavailable in the display.
- L.92–94 use regularized linear regression with a zero-centered Gaussian prior and a capped log-return adjustment after 20 scored sessions. Blend implied and historical variances equally until 20 paired sessions, then use inverse Brier losses with smoothing. The structured Qwen3-14B review is separate from numerical forecasts.
- L.95–97 report prospective calibration, forecast history and ranges in Research → Closing Forecast. Show closing probabilities beside QQQ selections, separately from expiration metrics.
- L.98 covers synthetic walk-forward and browser validation and shadow deployment. Prospective evaluation continues. Never promote based on in-sample fit or an individual trade.

### L.99–L.138 · QQQ Decision Desk development

The first implementation separates an economic scoring fix from a prospective shadow comparison. The latter processes the scheduled research shortlist only. No trade permission, routing or account changes.

| Scope | Implemented | Further validation or integration |
| --- | --- | --- |
| L.99–100 | Separate dollar EV from EV/risk for vertical profiles. One cross-strategy shadow score on the scheduled shortlist. | Preserve the original mixed scanner as the control. No unbounded exposure bypass. |
| L.101–106 | Optional local rate curve, escrowed discrete-dividend lattice, dividend watch, 64/128 step checks, SVI residuals and skew, six higher derivatives. | Automatic rate and dividend feeds pending. SVI used in research only. |
| L.107–114 | Seeded constant-IV, Heston, Merton and Bates terminal stresses, phase seasonality, Gaussian HMM filter, prior-only 0DTE probability adjustment, disagreement checks. | Fixed scenario parameters and model weights. Existing strike worker independently updates variance weights. No new fit claimed. |
| L.115–122 | Liquidity costs, two-sided size, local signed counts, synchronized peer breadth and optional index inputs. Separate paper and imported execution cohorts at 30, 60 and 300 seconds. | No new broker history calls. Real fill and cost accuracy requires comparable resolved observations. |
| L.123–130 | Conditional price and volatility stress, covariance-based peer stock shocks, 99% VaR and ES, marginal ES, integer quantity tests, exit target comparisons, possible later-expiry vertical rolls, existing position alerts. | Supported positions only. No automatic roll, margin calculation or position sizing advice. |
| L.131–138 | Independent Qwen3-14B comparisons, matched historical cohorts, hypothetical outcome attribution, deterministic abstention and owner-only UI with prospective reference-close scoring. | Realized trade attribution and independent unseen-session validation remain outstanding. No automatic promotion. |

### L.139–160 · QQQ same-day management research

L.139–147 compare entry price retention and timed exits, window duration, delay, capture and giveback. L.148–156 expose expiration and assignment cautions, cost sensitivity, difficulty, six management presets and Qwen context across strategies, Discovery and ticket. L.157–158 track sampled leg windows and narrowing alerts. L.159–160 freeze prospective estimates and compare delayed target capture to later quotes with equal session weighting and Brier score. Future review should compare unseen sessions against a fixed baseline with coverage and costs. Neither deployment nor a sample threshold authorizes orders.

### L.161–176 · QQQ probability stability

L.161–168 store distinct observed prices and probabilities by opportunity and principal, calculate 30/120/300/900-second means, adaptive exponentially weighted estimates, dispersion, recent change, acceleration and drop flags. L.169–172 evaluate previous expiry outcomes and scenario dispersion, provide bounded facts to Qwen3-14B and penalize instability in low-maintenance management sorting. L.173–176 add timestamped Discovery plots, leg-level Holdings alerts, scan-term ticket metrics and prospective QQQ research. Original ranks and execution gates remain independent. Also preserve nested inspector menus and introduce an adjustable live entry-window metric across symbols.

### Paper usability follow-up

Add a paired paper Market simulation alongside Day limit, exact contract selection after chain validation, distinct research confirmation for nonpositive expected P/L and diagnostic feedback. Preserve immutable fills, working orders and broker execution boundaries.

### Qwen recovery extension

Recover missed Decision Desk and Closing Forecast model passes from frozen evidence. Keep retrospective outputs in AI Research separate from contemporaneous commentary, candidate eligibility, notifications, scoring and execution. No trading permission changes.

### 2026-12-16 · Paper ledger reconciliation

Implemented expandable spread summaries, closed-fill filtering, owner-scoped reported outcomes and active paper position separation. Keep manual observations out of model calibration.

### Paired retrospective context

Added human-reviewed Qwen summaries in Fills and advisory strike cushion checks in live QQQ bear call comparisons. Evaluate usefulness prospectively before any change to quantitative probabilities.

### QQQ advisory expansion

Implemented adverse reversal detection, strike approach velocity, POP deterioration handling, historical failure comparison, profit retention evidence, Qwen comparison support and explicit no-trade decisions. Keep the live execution lock, quantitative probabilities and promotion requirements unchanged. Compare prospective evidence separately from archived replays.

### L.177–L.204 · Public news and QQQ

- L.177–184. Local source adapters, GDELT DOC, SEC submissions, additional Fed and BEA feeds, selected QQQ issuer rotation, dated weights, persistent deduplication, attribution and UTC time checks.
- L.185–194. Constrained local classification, severity, issuer exposure, novelty, disagreement, decay, observed price and volume, adverse reversal context, release windows and strategy exposure.
- L.195–204. News Intelligence view, Discovery explanations and comparison inputs, Holdings and Notifications warnings, advisory abstention, shadow reaction matching, accuracy counts, durable retries and manual review eligibility.

No broker permission expansion, paid data, automatic promotion or weight training. Live execution remains disabled.

### L.205–248 · Historical Replay

- L.205–212. Read-only Schwab QQQ, SPY, IWM, TLT and SMH intraday collection, QQQ daily closes, isolated local storage, range checks and full-session validation.
- L.213–224. Chronological price replay, volatility, momentum reversals, barrier touch and favorable-close calibration.
- L.225–232. Local archived-chain provider and offline JSONL adapter. Replay one-unit archived forecasts at three fixed exit times with explicit costs and exclusions.
- L.233–240. Prior-session entry window comparison, failure similarity and local Qwen3-14B review.
- L.241–248. Expanding walk-forward tests, matched benchmark comparisons and authenticated Historical Replay dashboard. Manual research eligibility only.

Do not substitute reconstructed market history for prospective shadow data. No paid data adapters, trade submission or automatic ranking changes.

## L.249–320 — Cross-market shadow research

- L.249–254. Separate local SQLite database, bounded jobs, calendar gate, retries and coverage display.
- L.255–266. Reconstructed component sessions, advancing count and volume share, relative concentration and sector rotation.
- L.267–284. Cboe daily series, Treasury curves, ETF baskets for credit, duration, currencies, commodities and international equities.
- L.285–290. Five BLS monthly series with local revision tracking. Original historical release vintages and broader macro coverage remain open.
- L.291–302. Daily peer correlations and one-day leads. Intraday regime cohorts and prior dates for comparable cases.
- L.303–308. Hourly half-percent strike trials and pre-session window comparisons. No inference about spreads filling.
- L.309–314. Low-priority local Qwen study and caution selection. No production ranking input.
- L.315–320. Matched walk-forward comparisons and owner-only dashboard. No automatic promotion.

This is a first implementation across these groups. Further evidence and missing inputs are tracked in 12.

## L.321–360 · QQQ futures study

See [historical futures replay](qqq-futures-history.md) for the bounded implementation and validation limits. Full nine-month intraday coverage, live model completion and evidence for promotion remain unverified.

## After L.360

[QQQ exit study](qqq-exit-retention.md) compares matched hold times, sampled profit targets and expiration. Collect additional dates for walk-forward validation before considering any change to recommendations.

## Entry profitability

[QQQ entry profitability](qqq-entry-profit.md) compares four entry rules and collects settled same-day outcomes for advisory checks. Validate on later sessions before changing any numeric ranking weights.

## L.361–580 · QQQ quantitative research
See the [implementation and coverage matrix](qqq-shadow-lab.md) for the first release, retained models and deferred research.

L.361–580 follow-up adds boosted and extreme-value tests plus daily profitability comparisons. See [follow-up experiments](qqq-shadow-lab.md#follow-up-experiments--december-24-2026).

## L.581–820 · QQQ event research
[Coverage and limitations](qqq-order-flow.md) document bounded Schwab collection, delayed Alpaca reconstruction, cost diagnostics, Qwen and validation.

## L.821–1040
The first L.821–1040 research increment is tracked in [Execution research](19-execution-research.md). Prioritize QQQ and /NQ credit spreads, low maintenance and Qwen 14B. Keep execution locked. Remaining gates include verified futures-option data, live sampling coverage, measured execution delay and prospective comparisons across independent sessions.

The event-driven increment adds bounded pending and open option subscriptions, delayed fills, cost rechecks and execution drift in the paper report. Next measure live subscription coverage, expired signals, fallback dependence, trigger-to-fill gaps and sensitivity across sessions. Verified /NQ option books and empirical calibration remain outstanding.

Execution history is now advisory context for eligible Discovery comparisons and automatic paper entries. Next compare decisions with and without this context on matched out-of-sample sessions, including skipped trades and unpriced exits.

## L.1041–1120

[QQQ order-flow comparisons](21-qqq-flow-comparison.md) covers the eight work areas. Reliability guidance is advisory. Direction estimates remain isolated pending stronger evidence. Forward tests of live inputs, strategy P/L and calibration remain open.

The QQQ comparison dashboard adds matched three-way period reporting alongside the existing pairwise historical diagnostic. Validate the first naturally priced three-way session against the closing reconciliation.

## L.1121–1250

[Managed QQQ study](22-managed-qqq-study.md) covers the initial implementation across all 13 work areas. Validate synchronized entry availability, matched exit evidence, memory inputs and walk-forward performance prospectively. No live promotion.

Three-portfolio memory follow-up uses prior closed results as common advisory context. Validate per-arm coverage and rank mapping as samples build. Keep adaptive weights isolated.

Monitor per-portfolio qualification and response status for both Qwen paths using the paired-owner dashboard. Continue independent verification of the actual impact on decisions.

## Session archive · 2026-12-26

[Closing reports and Qwen performance](23-closing-reports.md) adds paired review trends and archived paper results. Prospective managed outcomes and next-session eligibility still need market-session evidence. Live execution remains disabled.

## Qwen desktop power controls · 2026-12-26

[Qwen power management](24-qwen-power.md) starts in Monitor only. Windows pairing, user activity veto, S3 and S4 recovery require physical verification. The earlier successful wake was from full shutdown per the operator. No live execution changes.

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
