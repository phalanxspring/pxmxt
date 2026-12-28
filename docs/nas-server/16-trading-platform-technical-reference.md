# Trading platform technical reference

Use the actual repository tree as the authority for file names and interfaces. Earlier module names may have changed.

- Foundation: FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite for development; PostgreSQL compatibility.
- Provider layer: normalized Schwab market data and OAuth, credential ownership, token recovery, missing-liquidity and stale-data safeguards, resource-bounded discovery.
- Financial analytics: options pricing/Greeks, IV, probability, expected value, commission-adjusted economics, ranking and numerical safety.
- Portfolio/risk: contract-aware legs, scoped Greeks, stress and fractional valuation, concentration, risk manifests, unbounded risk, provenance/fingerprints.
- Monitoring: scoped identities, lifecycle, historical observations, completeness, clearance evidence, financial availability, expiration assessments, UTC timestamps, transactional persistence.
- API: Authentik bearer protection, market data/discovery, alert list/history/detail and pagination. Inspect generated OpenAPI and route/schema behavior before changing the contract.
- Development commands: use existing .venv/bin/python, .venv/bin/alembic and pytest. Cloud environment should reproduce the pinned dependency set after inspecting actual requirements and build configuration.
- Never invent an API route, index, test count, or schema based on this summary. Use source inspection and isolated runtime validation.

## Migration architecture
## Current Database Migration Architecture

The committed migration chain is:

| Revision | Purpose |
|---|---|
| `fc15451dafc5` | Monitoring persistence tables |
| `bde1e1719d76` | Portfolio alert lifecycle |
| `c8f42a91e603` | Monitoring completeness |
| `e7b31d94a602` | Historical observation provenance |
| `f2a84c71d905` | Resolved lifecycle identity index |

The migration graph has one verified head:

`f2a84c71d905`

Do not confuse the repository migration head with the actual production database migration state.

Production migration execution requires separate authorization.

Live PostgreSQL runtime and concurrency verification remain outstanding.

## Immediate audit scope

## Immediate Development Instruction

Begin:

**L.10.8 — E.7.1: Database and API Contract Audit**

Use commit:

`280648a`

Verify:

- Git branch.
- Full commit hash.
- Committed Git tree.
- Tracked working-tree integrity.
- Existing migration head.
- Relevant source integrity.

Perform a read-only inspection of the current database and API architecture.

Prioritize:

- Exact alert identity.
- Historical observation integrity.
- Monitoring completeness.
- Observation freshness.
- UTC serialization.
- Expiration alert compatibility.
- Authentication.
- Pagination.
- Database query performance.
- Backward compatibility.

The API must distinguish a retained historical financial observation from a current verified financial observation.

Do not present unavailable financial information as a successful current evaluation.

Do not modify source code during the initial audit.

Save the audit output to:

`/home/nodeadmin/Downloads/e7-database-api-contract-audit.txt`

Review the uploaded output before defining the implementation scope for E.7.2.

Continue development from the latest committed baseline rather than repeating completed milestones.

Maintain the project documentation update requirement throughout future development and conversation transitions.

**Current development starting point: L.10.8 E.7.1.**

**Current authoritative Git checkpoint: 280648a.**

## E.7.4 alert observation contract (working tree)

List items, detail and history episodes include an additive `observation` object. Clients reading older payloads must treat absent metadata as unknown. All times are UTC. The original observed_value and threshold_value belong to the source episode. Never infer current financial success from a value, lifecycle status, HTTP success or the absence of a diagnostic on a page.

- `observed_at` is the source snapshot evaluation time. `alert_created_at` remains the original creation time. `source_state` describes the exact category, metric, symbol and position at that snapshot. `last_verified_at` is the source time only when that identity was evaluated. It can describe an evaluated diagnostic and does not certify the full portfolio.
- `latest_cycle_at` is the latest persisted monitoring instant, ordered by evaluation time then snapshot ID. `is_latest_cycle` compares snapshot IDs. Equal timestamps alone cannot prove identity. `latest_state` describes the same exact key in that cycle. States are evaluated, unavailable, or not_evaluated. Missing evidence in a completeness-aware cycle maps to not_evaluated. Null denotes a legacy snapshot with no completeness contract.
- `latest_condition_cleared` reports explicit clearance for that key in the newest cycle. `resolution_confirmed` reports matching explicit monitoring clearance at this episode's resolution, even following reopening. Legacy implicit resolution supplies no such proof. Neither flag confirms broker settlement.
- `financial_evaluation_available` is true only when the latest portfolio-wide financial unavailability condition was evaluated and explicitly cleared. An evaluated but uncleared diagnostic yields false. Without affirmative evaluation evidence the value is null.
- `is_current_verified` requires an open episode sourced from the latest cycle, evaluated evidence for its exact identity and positive portfolio financial availability for non-expiration alerts. Expiration checks are independent. Evaluating a timing-unavailable diagnostic verifies the diagnostic only. This field does not measure elapsed wall time, market quote age, broker state or execution readiness. Check the latest cycle time separately.

## L.10.8 discovery endpoints

GET /api/v1/opportunities/{symbol} retains the four verticals. GET /api/v1/opportunities/standalone/{symbol} accepts long_call, long_put, short_call and short_put as repeated strategies. Both require bearer authentication. Set min_dte=0 and max_dte=0 for only today's exchange-local expirations. The scheduled regular session and remaining time filters apply. Same-day-only requests outside that session return 503. No live halt detection is implied.

Single-leg ranking uses executable-side quotes with sufficient displayed size, modeled opening commission, risk-neutral lognormal intrinsic expectation and net breakeven probability. Income sorts by probability, balanced by expected return on maximum loss, maximum_expected_value by net expectation. Unknown volatility, infeasible payoffs, insufficient liquidity and nonfinite values do not qualify. This is research. It has no fill guarantee, empirical win rate, broker margin estimate or exercise model.

Standalone short research is disabled by default. It requires ALLOW_SHORT_OPTION_RESEARCH=true on the server. It does not authorize trading. Short calls always fail the finite loss gate. Explicit research mode can show them only in excluded_unbounded_research, ordered by model probability with null loss and return on risk. Short puts use the full modeled loss at zero spot. Research mode never bypasses size, probability or maximum loss gates.

## L.11 read-only inventory

A trusted operator supplies a separately authenticated read-only client, approved account mapping, alias and a principal key derived from verified issuer and subject to app.services.holdings.synchronize. No HTTP sync or order endpoint exists. Serialize imports per account. The caller supplies the observation time and transaction interval. Activity cash flow does not imply realized P&L. Only explicit broker P&L fields are reported. Unsupported holdings remain visible and block option-only portfolio screening.

GET /api/v1/research/accounts/{alias} reads an imported snapshot for the authenticated principal. No live refresh is implied. Missing positions and flagged events remain pending until reviewed against broker evidence. Operator confirmations record event classification and matching activity and quantity evidence. Generic broker codes cannot prove a particular assignment or settlement automatically. Unattributed events require investigation. Live field conventions, corporate actions, cost basis, account permissions and completeness of broker history need independent validation.

The screen_addition service requires a verified contract master, pricing inputs, account age bound, opening costs and explicit risk limits. It checks a combined portfolio, excludes overlapping contracts and standalone shorts, and blocks warnings, breaches, unknown buying power, incomplete coverage and unresolved holdings. It provides no broker margin guarantee. Migration bf913c2a8e71 is development-only pending separate deployment approval.

## Offline research contracts | December 13, 2026

The trusted importer supplies an authenticated owner key, UTC availability times and a SQLAlchemy session. It commits or rolls back the unit of work. No HTTP write endpoint, background job or new provider subscription is enabled. Use series keys matching [a-zA-Z0-9_.-]{1,64} for API retrieval.

- app.services.history.capture_chain archives normalized intraday quotes under the first availability timestamp. chain_at selects the most recent available snapshot as of the query. backtest accepts up to 1,000 supplied forecasts, prices displayed size at bid/ask with two-sided fees and slippage, and records exclusions. Walk-forward summaries use completed training outcomes and separate censored holdout trades. Review exclusions alongside closed-trade drawdown, tail statistics, Brier score and EV error. The caller must align forecast horizons with exits.
- publish_context consumes the owner's archived chain and supplied daily bars. Require consecutive completed sessions. Nearest-strike IV and skew are approximations. IV statistics require 20 comparable prior dates. Event coverage is unknown when null. An empty list means no matching announced events within seven days in the supplied calendar.
- Await app.services.assessments.assess on a trusted server discovery result, with a dedicated session. The top ten returned candidates retain discovery order. Evidence includes contract IDs, rank, strategy and modeled values. Assess within 60 seconds of the chain during the session. Same-window owner context is optional. Never treat this timestamp as proof of current portfolio clearance.
- Inference defaults off. A trusted caller can supply a local model ID for the loopback-only OpenAI-compatible chat endpoint on port 1234. Requires HTTPX (tested 0.29.0). No proxy environment, redirects, credentials, contract identifiers or account details. Five-second overall timeout and 16 KiB reply limit. Only a metric name may be selected. Python renders the comparison and defaults to maximum loss on inference errors. Agreement measures selection of this default only. Portfolio review remains required and execution is always disabled.

Authenticated GET under /api/v1/research reads the latest archived record for the issuer and subject. Missing or foreign records return 404. Use accounts/{alias}, context/{symbol}, replays/{run} (summary only) and assessments/{run}. A GET never initiates collection, inference or trading. Display timestamps and data gaps explicitly. See tests/test_{history_replay,context,assessments}.py for synthetic importer examples.

## L.15 first dashboard slice

FastAPI serves /dashboard and two allowlisted assets from app/web without a build step. The HTML shell contains no private data. Use HTTPS or a localhost development origin. The temporary sign-in form accepts an existing Authentik API access token and calls GET /dashboard/session (204 for an authenticated principal). The script retains the bearer in memory, omits cookies, refuses redirects and does not send the token to /health. Disconnect clears the desk locally. It does not revoke the token at the issuer. An HTTP 401 clears the desk. Expiry is detected on a protected request. There is no background refresh.

Discovery issues a provider-backed GET only on explicit Scan. Configure a mock provider for development. The default bull put scan uses 7 to 60 calendar days and high probability income ranking. Expand results for modeled cost, risk and leg information. No order controls exist. Alerts use the existing authenticated monitoring scope. History uses all four identity fields, 20 rows at a time. Verification applies to a stored cycle and makes no wall-clock guarantee. Research reads use issuer and subject scoped archives. Enter the imported account alias, symbol or run ID. Missing records have no live fallback. Health reports only process availability.

Run python tests/dashboard_smoke.py in an isolated environment with Firefox installed. The harness serves only static fixtures over loopback, uses a fresh browser profile and intercepts fetch with synthetic responses. API authorization and asset headers are covered separately by tests/test_dashboard.py.

## L.15 risk and scan controls

The Risk tab reads GET /api/v1/research/accounts/{alias}/risk. A trusted operator first calls app.services.dashboard_risk.publish_risk in a transaction with the same authenticated owner namespace and alias as the import. Supply an aware evaluation instant, independent contract master and Mark objects keyed by exact contract symbol, plus RiskLimitConfig. See tests/test_dashboard_risk.py for a synthetic example. No write API, scheduled imports or live provider access were added.

The initial research budget is 1–200 option holdings and a maximum 60-second age for both the account and each mark at evaluation. These are software defaults for this publisher. They do not establish current trading eligibility. Every option must reconcile with contract metadata. Holdings are evaluated as individual positions without spread netting. A more recent account observation hides the older report. Missing, foreign and superseded reports return 404. A failed recalculation does not erase prior evidence. Always examine the archive timestamps.

The risk view shows signed net Greeks, model risk, scoped checks and instantaneous repricing for two illustrative stresses (spot down 5% with IV up five percentage points, spot up 5% with IV unchanged). Coverage refers to configured checks. Inspect each observation state separately. The timer compares device time to server-derived model cutoffs. It never updates the valuations, infers settlement or clears exposure. Execution remains disabled.

Discovery scan settings apply per view. Inputs cover quantity, minimum modeled net probability, maximum modeled loss, volume, open interest, leg spread and quote age. The browser converts probability percentages to fractions and displays the applied ranking policy. Navigation discards edits. No persistent policy or research-mode change is made.

## Local Qwen lab

This isolated development application requires the project development environment including the tests package. It is separate from the authenticated dashboard. From the project root run the launcher below, substituting the trusted private LM Studio host for PRIVATE_IP.

```sh
LAB_LLM_URL=http://PRIVATE_IP:1234/v1 ./demo/start-lab.sh
```

Open http://127.0.0.1:8765/ on the same machine and press Ask Qwen. Stop a foreground instance with Ctrl+C. The launcher uses a clean environment, ephemeral home, in-memory storage and loopback listener. It does not install a service. No credentials or user-entered text are needed. Do not expose this synthetic demo through a public listener or proxy. LAN HTTP is unencrypted.

Choose a vertical pair, time horizon and deterministic profile. The fixed fixture represents SPY at 100 on December 11, 2026 at 15:00 UTC. The same prices are reused across expirations to illustrate model sensitivity. Research mode relaxes profitability filters. No training, profitability validation, portfolio clearance or execution is performed.

The adapter defaults to loopback. The lab explicitly supplies a private numeric IPv4 endpoint on port 1234 and the model qwen/qwen3-14b. Structured output is restricted to one metric. Python verifies the choice and computes the comparison. Timeout or malformed output selects a labeled maximum-loss fallback. Results disappear on a new comparison or reload. The existing authenticated dashboard continues to read archived assessments.

## Schwab ticker and simulated execution

Use the authenticated /dashboard application, separate from the synthetic Qwen lab. Discovery offers suggested tickers and accepts typed symbols. Get quote requests one provider observation. The underlying quote endpoint has no delay certification. Inspect the timestamp and source. Scan independently obtains a chain. No account number or token goes into an order ticket.

Expand an eligible vertical, choose Preview paper order, inspect both contracts, opening fees, limit and risk, then explicitly confirm or discard. Paper policy re-runs discovery using the chosen expiry, default eligibility thresholds, 1–10 spreads, multiplier 100 and assumed $0.65 per contract per leg. Both quotes, chain and underlying must be at most 15 seconds old during a scheduled session. The preview lasts 30 seconds. Displayed long ask and short bid set the signed net credit per share (negative for a debit). A confirmation requires both legs in size and a fresh eligible match. A worse net price or higher modeled loss cancels the simulation. Unavailable evidence blocks confirmation. No partial fills or resting orders. These simulations do not model exchange queues, routing, assignment or real fills.

Authenticated POST /api/v1/paper/preview creates a private ticket. POST /api/v1/paper/orders/{id} accepts only an explicit confirm_paper_fill action and records a simulated receipt. Idempotency applies to a single preview ID. Discarding a ticket leaves it to expire. GET /api/v1/paper/orders returns 20 receipts by descending record ID with offset pagination. After a timeout check history before creating another preview. Data uses the existing research_snapshots table. No live order endpoint or broker account access is part of these routes.

## Authentik sign-in for the paper dashboard

Use http://127.0.0.1:8766/dashboard on NASDAQ. Register that exact URL as an additional strict redirect URI on the Authentik OAuth2 provider associated with the API. Preserve existing entries. Host, port, path and trailing slash must match. Use the same tab. The synthetic options lab is separate.

The development default DASHBOARD_ORIGIN is http://127.0.0.1:8766. For another origin explicitly configure it server-side, register its /dashboard callback and use HTTPS outside loopback. Retain the existing AUTHENTIK_ISSUER, AUTHENTIK_AUDIENCE and AUTHENTIK_JWKS_URL. AUTHENTIK_CLIENT_ID defaults to the API audience. If the provider requires client authentication, supply AUTHENTIK_CLIENT_SECRET only through the server's protected environment. Never put it in frontend files, logs, chat or Git. The client must obtain an RS256 access token accepted by the existing API.

Sign in with Authentik starts authorization code flow with S256 PKCE. The server keeps a one-use verifier and state for up to five minutes, capped at 256 outstanding attempts. The tab keeps a temporary binding in session storage and removes it on return. The callback strips query parameters from browser history. Access logs must omit callback query strings. The development server runs with access logs disabled. The token endpoint is contacted server-side. Only an access token validated against the configured issuer, audience, expiry, subject and signing key is passed into dashboard memory. Refresh tokens are discarded. Disconnect clears the local view and bearer. It does not sign out of Authentik globally. Manual API token entry remains an alternative.

This design assumes one development process. A restart invalidates pending sign-ins. Multi-worker deployment requires coordinated one-time state, rate limiting, proxy configuration and logging review.

## Hosted paper dashboard

The canonical launch URL and Authentik strict redirect URI are both https://api.nasdaq.it.com/dashboard. The existing Cloudflare tunnel connects to NASDAQ port 8000. Use the user unit pxmxt-paper.service with one worker and proxy header rewriting disabled. The hosted entry point requires the exact TCP peer, Host and forwarded HTTPS scheme. Do not put another proxy between the connector and this listener without reviewing those checks. The deployment does not expose the synthetic lab or API documentation. The application validates Authentik bearer tokens. Verify provider access policies and restrict the application to intended users before sharing.

The unit loads DASHBOARD_ORIGIN, DASHBOARD_BIND_IP and DASHBOARD_TUNNEL_IP from ~/.config/pxmxt-paper/route.env and uses the existing protected project environment. Persistent paper storage is ~/.local/share/pxmxt-paper/paper.db, separate from the project database and previous temporary development data. The current symlink selects a snapshot of app/ only. No automated pull or mutable working tree is served. Run systemctl --user status pxmxt-paper.service for status. Update a tested application revision with deploy/update-paper.sh COMMIT. It retains previous releases, switches the symlink and checks the external health endpoint. Rollback covers application files only. Database migrations, dependencies and unit changes require separate review. Confirm login and authorization after releases.

The old root-managed trading-platform-api.service uses the same port. Its enabled state must be reconciled before relying on reboot. The application user cannot modify that unit here. For unattended startup an administrator can disable the old inactive unit and enable lingering for nodeadmin after reviewing the other user services. Keep only one owner of the port. Do not launch parallel Uvicorn development servers.

## Discovery data unavailable

An authenticated scan can return HTTP 503 when a provider response lacks an eligible underlying price. The dashboard reads the structured rejection code and reasons. A stale observation is distinct from delayed data, scanner capacity and provider initialization failures. For a quality rejection use View latest quote to inspect the separate underlying snapshot. It does not make a rejected chain eligible.

Discovery quality errors preserve the existing JSON contract. Optional X-Discovery-Session and X-Discovery-Next-Open headers describe the scheduled NYSE session used by the scanner. The browser formats the next opening in the local time zone. X-Discovery-Stale-At is the most recent rejected stale underlying observation, shown in UTC. Session hints are omitted if the schedule cannot be resolved. None of these hints modifies quote freshness or enables paper fills.

## Streaming Discovery

Editing a ticker or filter waits 550 ms after the last input before opening an authenticated fetch stream. Start live begins immediately. Scan once retains the original GET behavior. Pause live clears current rows. A hidden tab suspends automatic updates and resumes on return. Changing views, signing out, fetching a separate quote or opening a paper preview stops the feed. No preview or confirmation is triggered by a refresh.

GET /api/v1/opportunities/live/{symbol} and /api/v1/opportunities/live/standalone/{symbol} use the existing query schemas and authenticated bearer header. Server-sent events contain a status and a validated snapshot or an error. Status 204 ends a batch and the browser reconnects after the usual interval. Each batch polls the existing chain provider up to six times with eight seconds between completed scans. This is periodic reranking, not a tick feed. The single-process deployment allows six concurrent streams with the existing scan semaphore released between scans. The browser retries transient failures and waits for the scheduled open on a closed-session rejection.

Rows are matched by strategy, expiration and ordered contract identity. Rank movement and net probability changes in percentage points compare consecutive displayed snapshots. The earliest remaining quote, chain, underlying or bearer freshness budget controls removal, subject to a 20-second display ceiling. Accurate device time is required. The order ticket remains subject to independent repricing and confirmation.

## PXMX-T workspace

The black and red interface keeps System health and Disconnect in the header. Workspace includes Discovery, Holdings, Risk and Notifications (open alerts and episode history). History includes Paper orders, Discoveries and Fills. Discoveries keeps up to 30 successful scans in tab memory, replacing the latest result per live stream. Disconnecting or leaving the page clears this list. Orders and simulated fills remain owner-scoped in the paper database. Research includes Market context, Assessments and Replays. On narrow screens, open navigation with the menu button.

GET /dashboard/health requires authentication. The check runs on demand with a shared 15-second cache. Schwab availability tests the TLS connection only. Qwen checks whether the configured private LM Studio host (DASHBOARD_QWEN_HOST, port 1234) lists qwen/qwen3-14b. NASDAQ node status reflects the hosted process response. None of these tests confirms OAuth entitlements, prices, inference quality, orders, hardware or database health. The public /health endpoint remains unchanged.

## Live Discovery comparisons

Live Qwen analysis defaults on in the dashboard and can be switched off for the page session. Scan once is unchanged. Authenticated live clients opt in with `X-Discovery-Analysis: qwen`. The server sends the ranking first, then a comparison keyed by snapshot_id within the display lifetime. Clients without the header retain the original stream. Comparison history resets at each six-snapshot reconnect and on filter changes.

The configured private LM Studio host receives up to 25 ranked strategy names and modeled POP, expected net P&L and maximum loss, with prior rank matched by contract on the server. Transport uses HTTP over the trusted LAN. Qwen3 14B chooses a preferred rank, an alternative and the deciding metric. The first rank in analysis.ranks now denotes the model selection, which can differ from the scanner leader. The dashboard verifies the reported advantage at displayed precision before showing a preference. Ties or contradictory reasons yield a neutral comparison. With a supported choice, the view explains the difference, trade-offs and relative standing, and each expanded result compares its metrics with the selected result. The scanner leader change still tracks rank 1. No model prose, ranking changes or order actions are accepted. One inference at a time per worker, bounded by 4.5 seconds and remaining freshness. Busy, disabled or failed inference uses a labeled rules fallback when evidence is available.

## Last-session Discovery preview

The authenticated dashboard requests X-Session-Preview: include on live subscriptions. Default dashboard DTE is 0–60. Scan once and ordinary API calls keep current-only semantics. Off-hours scans check every 45 seconds or sooner at the next scheduled NYSE open. In session the normal refresh cadence applies. The preview uses Schwab's latest returned chain, with a timestamp floor at the previous trading session's open. There is no stored closing-price archive or simulated price substitution.

The session_preview frame identifies view-only rankings valued at scan time using older quotes. Individual quotes are selectable by expiry even when ranking filters eliminate every opportunity. The counter uses elapsed time since the oldest input for each ranking and the actual quote timestamp for each contract. When current and older contracts coexist in an otherwise current scan, older_quotes displays the latter separately. Stale rankings remain excluded from paper tickets and dashboard scan history. With Live Qwen analysis enabled, Qwen can compare ranked previews using the same limited metrics as live comparisons. The prompt flags historical inputs, and the panel shows the oldest compared input age. Raw quotes alone do not trigger analysis. Comparison history resets between stale and fresh data. Invalid metadata, future timestamps, missing qualifying underlying observations and older sessions still fail quality checks. Provider and resource limits still apply.

## Discovery session defaults

The authenticated dashboard session response retains HTTP 204 and adds X-Discovery-Session and X-Discovery-Transition-Ms from the NYSE schedule. Discovery checks on entry and at scheduled boundaries. Holidays and early closes use the same calendar as last-session previews. If a schedule cannot be confirmed the UI falls back to regular defaults, suppresses paper preview buttons and retries in 30 seconds.

| Filter | Closed preview | Regular session |
| --- | --- | --- |
| Symbol | QQQ | SPY |
| Strategy | All strategies | All strategies |
| Minimum net POP | 40% | 60% |
| Maximum loss | $5,000 | $500 |
| Minimum volume | 0 | 50 |
| Minimum open interest | 0 | 500 |

Both start with 0–60 DTE, 15% maximum leg spread and Qwen enabled. The Qwen toggle remains under user control. The symbol follows the preset if it matches the outgoing default. Other tickers persist across the switch. Active streams restart with the new filters and paused streams stay paused. Stale results stay view-only even during regular hours. Filters for displaying results do not change the server's order policy.

## Combined strategy discovery

Both live and single scans default to All strategies. A single expiration dropdown covers today through the selected DTE, from 0 to 60 inclusive. Individual strategies retain their existing endpoints. The combined endpoints /api/v1/opportunities/all/{symbol} and /api/v1/opportunities/live/all/{symbol} share one chain, one valuation time and one workload budget per scan. Combined scans request 16 strikes by default to leave room for both option types and both vertical directions. Large chains can still exceed the service limits. Narrow the DTE window or select a single strategy in that case.

The hosted configuration scans four verticals and two long options. Standalone short research depends on the existing server flag, and unlimited-loss calls remain excluded from eligibility. Mixed results use net POP for high probability, expected return on risk for balanced and expected net P&L for maximum expected value. Results use expected net P&L as a secondary key. The same ordering feeds Qwen. Single-strategy ranking and stale order restrictions are unchanged.

## Trading views, market evidence and P/L graphs

The authenticated header defaults to Paper Trading. Live Trading is a read-only market view. It suppresses simulated tickets, fills and paper history, aborts pending paper views and blocks paper API actions from that view. No live order endpoint or broker trading permission is added. Stale results have no order controls in either mode. Disconnect restores the default.

Start live requests X-Discovery-Details: include alongside session previews. Each ranked result expands into P/L graph and, when enabled, Qwen explanation. The latter compares the result with the selected rank and displays per-leg contract volume, open interest, displayed bid/ask imbalance, available depth, classified flow and sampled call/put totals for its expiry. Imbalance is 100 times bid size minus ask size divided by their sum, unavailable for zero total. This is displayed interest, not an aggressor classification.

The Qwen-enabled dashboard sends only the requested symbol and fixed region/language options to the public Yahoo Finance ticker RSS endpoint. Up to three recent titles within four days are cached for five minutes and included as untrusted text with structured local model inputs. News can postdate a stale chain. The model selects a contextual emphasis when available in addition to its pair and decisive metric. Titles render as plain text. Discovery ranking, modeled POP and financial calculations remain independent. Detailed inference is limited to five seconds within the snapshot lifetime.

On fresh live results only, one concurrent Schwab OPTIONS_BOOK subscription per worker may read streamer preferences and subscribe to displayed contracts. The dashboard shows available depth summed across up to five levels per side as of evaluation, at most 15 seconds old. Subscription startup, missing entitlement, concurrency or unavailable books can leave depth blank. No account activity subscription. Optional ~/.config/pxmxt-paper/signed-trades.json is a local mapping keyed by exact contract symbol with as_of (timezone-aware ISO), buy and sell (nonnegative integer aggressor-classified contract totals in the trailing minute). Maximum file size 256 KiB. Accept only as-of times within 30 seconds before evaluation. No writer or signed feed was provisioned. Missing evidence is unavailable, never inferred from quote sizes.

Observed P/L uses the first displayed executable-side entry plus modeled opening fees, then quote midpoint marks at distinct latest leg timestamps. It assumes no actual fill. Session memory retains up to 240 points per opportunity including the first and up to 250 identities. History restarts on scan changes and separates stale from fresh marks. Modeled paths move the underlying linearly to −5%, flat or +5% from current spot with constant implied volatility, Black–Scholes pricing and intrinsic payoff at expiry. Graphs omit closing expenses and slippage. The time axis is UTC and the value axis is USD.

## L.25 Hosted execution boundary

The hosted wrapper allows POST only for dashboard authentication start and exchange. Other POST paths return 405 after host validation. Neither mode offers ticket preview or submission, including on fresh data. Internal simulation routes remain in the underlying application. Continue serving through app.hosted. Sorting changes presentation only and preserves the original opportunity ranks used by Qwen.

## L.26 Research dashboard

Market Intelligence uses authenticated all-strategy Discovery streams for 0–60 DTE with preview support. IV is the unweighted mean of available displayed contract IVs. Size imbalance uses summed bid and ask sizes of unique ranked legs. Per-expiry put/call volume covers sampled strikes. These proxies do not classify trade direction. Ticker headlines, depth and locally classified trades depend on availability. Historical context remains separate.

Discovery with Qwen requests X-Research-Samples set to include. The stream records server-derived evidence in research_snapshots as discovery_sample under the authenticated issuer and subject. This adds a research logging side effect to opted-in subscriptions. It requires no migration. No credentials, raw headlines, account records or order instructions enter the sample. The research logger samples by symbol at one-minute intervals, 30 minutes for stale previews, resetting when freshness changes. Only supported Qwen pairwise choices are tagged as picks. Rules-only samples may still supply strategy evidence. Archive failure must not authorize execution or hide rankings.

GET /api/v1/research/samples/{symbol} requires inclusive start and end dates in UTC. Reads at most 2,000 recent samples plus a truncation check, including lookahead for exits. Without a strategy it evaluates Qwen picks. With strategy it chooses the first matching ranked opportunity meeting minimum net POP, deducting extra USD per trial. Selection precedes exit lookup. Match symbol, strategy, expiry, ordered contracts and quantity to the first fresh midpoint with a newer quote observed in a scan 300–390 seconds later. Score an alternative only on the same exit sample. Stale, pending and unmatched observations receive no P/L. Drawdown measures peak-to-trough cumulative simulated P/L ordered by exit time, starting at zero. Head-to-head accuracy counts strict wins over paired alternatives. This does not score calibration of expiration probability.

GET /api/v1/research/catalog lists caller-owned offline assessment and replay IDs from the last 100 visible records. Earlier offline result APIs remain accessible. All hosted execution restrictions from L.25 remain in force.

## L.27 Order input

Discovery expands to a Place order button. Its native modal keeps draft terms in memory only. No order submission, account lookup or persistence is connected. Escape, close, sign-out or scan reset discards the draft. A one-shot ticket can start the same Discovery feed and filters. Quote refreshes match symbol, strategy, expiry and ordered legs. Missing rows or expired frames mark the last snapshot stale and disable quote shortcuts. Changes to limit, quantity and per-contract fee remain local.

Net cash equals signed limit times quantity times multiplier less the opening fee for each contract. Round trip assumes equal closing fees. Expiration estimates use only opening fees. Estimated standalone buying power uses maximum expiration loss, with an optional manually entered balance. Broker portfolio offsets, margin schedules, early assignment and exchange fees are outside the model. Time in force is illustrative. POP and expected P/L stay at scan assumptions. Each leg's zero-intrinsic-value probability uses the existing risk-neutral model at strike, leg IV and remaining valuation time. Position Greeks apply signs, quantity and multiplier to per-share Black-Scholes results. Theta is daily and vega is per volatility percentage point.

## L.28 Schwab balances and ticket projections

The only additional hosted POST exception is /dashboard/schwab. It requires same-origin JSON, a custom header, verified bearer identity and a single local owner mapping. Credentials, account numbers and broker hashes must stay out of logs, chat, Git and Qwen. The NASDAQ operator provisions a random 128-bit lowercase hex code in ~/.config/pxmxt-paper/ticket-pairing with mode 0600 inside the private 0700 directory. It expires after 24 hours. Pair once inside the authenticated ticket. Exclusive creation of ticket-owner binds the verified issuer and subject digest. Success consumes the pairing file. Another login cannot rebind. No remote reset. Local binding or credential changes require operator authorization.

Use Load Schwab accounts then select a masked account. The SDK retrieves account mappings and selected current balances with no additional fields. The browser gets only masked suffixes, process-scoped opaque references and allowlisted figures. Balances clear after 60 seconds. Preview with Schwab uses the dedicated SDK preview_order method and a server-built single-leg or vertical limit draft. No arbitrary order JSON, routing, confirmation, history or positions calls. Fresh live rankings supply owner-bound, short-lived handles. Reconnect the live scan after pairing if necessary. Execution stays blocked. Broker maintenance requirement is account-wide. Projected buying power, commission and fees depend on the preview response. Missing fields remain unavailable. Round trip doubles projected opening commission as an estimate. Draft edits clear projections.

The dashboard displays UTC, America/New_York time with seasonal abbreviation and a countdown using the existing NYSE session boundary. During regular hours the indicator shows Market open.

## L.28.1 Account diagnostics

Order holds prices, quantity, limit and expiration estimates. Schwab contains owner pairing, masked selection and projections. Legs shows per-contract observations. Risk & fees contains editable local fee and buying power, modeled impact and Greeks. Draft state is shared across the four views. Broker HTTP 401 or 403 during account lookup maps to a sanitized HTTP 502 with schwab_account_access_denied. Dashboard 401 still ends the login and dashboard 403 is distinct from broker denial. Preview denial leaves retrieved balances intact. No raw broker message is forwarded.

## L.30

Hosted single-worker monitor uses paired owner GET/POST /dashboard/holdings. The private holding-watch file retains account binding, masked suffix and monitoring preference. Server polling targets 15s in session and 120s closed plus request time. Up to 100 positions, 240 chart observations per position and 100 recent exit transitions are held in memory. Qwen receives anonymous metrics in rotating batches of up to 12. Closed or stale observations cannot produce current recommendations. Profit windows check favorable displayed exit price, size and positive open P/L before costs. Two consecutive P/L declines or crossing from profit to nonpositive can trigger a review. In-app alerts only.

Ticket full-fill outlook uses a 60-second target chosen for display. Fresh live quotes only. Insufficient displayed size or a limit beyond midpoint is Limited. A spread or need for improvement otherwise yields Uncertain. A single leg meeting natural price and size is Favorable. This heuristic has no measured time-to-fill distribution. Neither this indicator nor AI changes any order gate.

## L.31

Live plot context supplies years, rate and dividend. Browser uses the original scan IV (interpolated breakeven IV for verticals) and undiscounted risk-neutral expected intrinsic values plus signed draft cash after opening fees. Extremum probabilities use terminal strike tails. Expected return divides by finite positive maximum loss. A seeded 1,024-path geometric Brownian simulation produces ten sampled P/L bins and 31 pre-expiry checks of discounted theoretical exit marks less matching closing fees against half the net maximum profit. Time is the mean first sampled hit among successful paths. Execution scenario multiplies user fill fraction by draft EV less assumed incremental slippage times units. Qwen compares original ranked contracts independently of edited order economics.

## L.32 and initial L.33

The single hosted worker runs a separate QQQ sampler while the local file ~/.local/share/pxmxt-paper/qqq-research/enabled exists. Removing that opt-in file pauses new cycles within a minute under normal conditions without erasing history. User lingering supports boot and logout. The provider still requires valid Schwab authorization. No dashboard login, selected account, Qwen or external news feed is required for collection.

Regular NYSE session slots begin 15s after open and recur every 300s until close. A missed first-minute window is skipped. One committed slot claim prevents duplicate reads after restart. Shared discovery capacity can reject a busy slot. No backfill. Rejected slots are counted, missed slots while offline are absent. Disk free below 5 GiB suspends collection. A dedicated local SQLite archive samples.sqlite stores gzip JSON, original count, eligible chain, timestamps, policy and up to 25 research rankings. Existing risk limits and single-short restrictions remain. QQQ only, both sides, requested strike count 16, 0–60 calendar days. Expiration-only or stale view previews never enter collection.

On successive samples 270–330s apart, matching contracts require newer quotes, positive bid and matching expiry and multiplier. The prior entry crosses the displayed spread at unit quantity. Subsequent marks are midpoints, without assumed exit commissions or fills. Research → Market Intelligence shows paired-owner aggregate status via GET /dashboard/collector. The three mark baselines use the same matched contracts. Black-Scholes and 128-step CRR use observed IV and zero continuous rates and yields. The third carries the prior midpoint forward. Compare mean absolute dollar differences per share, not expiration win rates. No automatic changes to production ranking or risk policy.

## L.34–L.41 research release

Research → Model Lab loads the latest eligible QQQ archive via paired-owner GET /dashboard/model-lab. Select from up to 78 saved samples, choose rank, target, stop and stress setting, then run models. A pinned slot preserves comparison identity across collector updates. No backfills, order APIs or additional data subscriptions. No production database migration. The existing separate private sampler includes rolling daily statistics and held-out residuals in new compressed records only.

* L.34 fits annualized raw SVI variance independently by expiration, preferring OTM input at each strike. It requires seven distinct strikes, positive bids, ask no larger than twice bid and IV RMSE at most five points. Grid checks screen butterfly density and calendar crossing within overlapping supports. No global arbitrage guarantee or extrapolation. See Gatheral and Jacquier, https://arxiv.org/abs/1204.0646.
* L.35 simulates 10,000 seeded paths per scenario using calendar time. Regular-session exit checks use approximate Black-Scholes marks with instantaneous path variance, original half spreads and matching closing commission. Settlement uses intrinsic value. Strike touch and profit/stop hits can be missed between checks. Target times condition on target-first paths. Unbounded upside has no fractional profit target.
* L.36 requires consecutive complete prior sessions. HAR regresses intraday realized variance on daily, five-day and 22-day means after 45 days. Gaussian variance-targeted GARCH(1,1) uses at least 60 last-to-last returns. Both annualize by 252. Up to 120 prior sessions of summaries travel with the sample. Feed gaps can delay estimates.
* L.37–38 use full-truncation Euler Heston paths and compensated lognormal compound Poisson jumps separately and together. Initial variance is squared mean leg IV, mean reversion 3, long-run variance equal to initial, vol of variance 0.35 and correlation -0.65. Log jumps have mean -0.025 and SD 0.04. The manual stress switches intensity from 2 to 12 per year. Rates and yield come from the archived scan (zero defaults). References https://academic.oup.com/rfs/article-abstract/6/2/327/1574747 and https://pages.stern.nyu.edu/~dbackus/Disasters/Merton%20jumps%20JFE%2076.pdf.
* L.39 shows observed size, volume, open interest and estimated spread cost. Separate offline command python -m benchmarks.fill_study accepts authorized anonymized JSONL only, one resolved QQQ observation per attempted order with a unique synthetic sample number, start_utc_seconds, strategy, quantity, displayed_size, improvement_cents and full_by_60s boolean. Include misses and partial fills as false. It reports Wilson uncertainty and Brier score on the last fifth of each cohort. At least 100 outcomes resolved before the first holdout order are required. No automatic data import.
* L.40 uses inverse per-share MAE with a 0.0001 floor, shrunk 20% toward equal weights. Freeze on first sample each session using up to 60 prior recorded days with at least 100 matched observations over five or more days. Only later common observations count for forward scores. The three predictors carry prior Black-Scholes, CRR and midpoint marks forward. This evaluates five-minute prices only. No expiration probability is recalibrated.
* L.41 passes aggregate scenario numbers only to local Qwen on request. The model can select one allowed comparison key. The UI calculates the displayed range directly and labels unavailable inference. One model request at a time. No influence on trading gates.

## L.42–L.51 local AI research

Research → AI Research fetches paired-owner GET /dashboard/ai-research with no-store. Refresh research loads the latest 12 QQQ reviews, most recent report of each kind, 30-day strategy and matched outcome statistics and bounded process telemetry. Model calls, failures, p95 and output throughput cover the most recent 256 transport attempts. Throughput includes latency. No prompts, responses or account data enter telemetry.

Discovery asks for one compact relative strength and counterpoint per displayed opportunity in existing context-enabled requests. Accept only a complete ordered set of valid tags. Same snapshot, freshness, stale-preview and login deadlines apply. Up to 6.5 seconds of remaining refresh budget for context analysis. Rule-based comparison remains the fallback. Holdings adds short-window direction, profit giveback and a constrained reason tag. The illustrative warning threshold is 50% of a positive three-sample peak lost with a net decline over three observations within 75 seconds, excluding related legs. Direction and capped percentage may go to the local model. Raw P/L, identifiers, quantity and account details do not.

The hosted serial background worker shares the local Qwen endpoint. It yields before starting a job if an interactive request is active. An already-running background call may overlap an interactive call. QQQ only, no new Schwab calls. Uses existing enabled file and disk guard. To pause AI independently, create ~/.local/share/pxmxt-paper/qqq-research/pause-ai. The sibling private ai-research.sqlite stores historical review and report JSON and matched outcomes independently of the market sample archive. No production migration. The assistant does not change model weights.

Each current five-minute sampler slot with ranks is eligible in its first 155 seconds. Analyst, blind challenge and arbitration are separate calls to one model. Arbitration can abstain and cannot select the vetoed row. Only completed in-slot decisions are recorded. Inputs include strategy, DTE, POP, EV, max loss, displayed size, combined spread, available public QQQ headlines and prior summaries with up to eight matched cases. No backfill of missed decisions. Unique session and slot identifiers prevent duplicate reports. The next adjacent archived sample supplies a change from quoted entry to later midpoint for matching contracts. Exclude missing labels and decisions made after the follow-up. Against rank one count strict wins only when picks differ and both changes exist. These observations may overlap and are not fills or expiration labels.

Session regime interpretation uses four consecutive five-minute spots at quarter-hour slots. Headline classification uses the existing public QQQ feed, not a verified economic calendar. Additional windows are within one hour before open, five minutes to six hours after close, overnight from six hours after close, and across exchange weeks. Scheduled reports combine structured model choices with measured outcomes and model price errors when available. Reports with empty evidence carry no trading authority.

### Operations · L.52–L.67

The hosted lifespan runs Operations under the QQQ enabled marker and 5 GiB disk reserve. pause-operations stops new scheduled cycles. pause-ai suppresses new scheduled model work. Public feeds refresh every four hours, indexing every two minutes and specialist review every 15 minutes during sessions. Overnight work uses the existing session schedule and persists completion by session. One underlying quote batch per regular five-minute slot is claimed before I/O for SPY, IWM, TLT and SMH. QQQ comes from the archived chain. Missing or misaligned observations cannot contribute a paired return.

The local operations.sqlite file is created with mode 0600 in the QQQ research directory. No Alembic change. GET /dashboard/operations reads worker and study snapshots. Authenticated same-origin JSON POST permits only ask, stress and trades with X-Dashboard set to operations. The paired owner and current selection guard account reads. The UI never passes trade history to the model. Questions and retrieved text go to the private inference endpoint. Leave sensitive information out of questions. No tools are exposed to the model. DASHBOARD_RESEARCH_MODEL can select another model for deep reviews and synthetic checks after separate evaluation. Default remains qwen/qwen3-14b.

Study windows cover up to 6000 adjacent matched slots split by day 80/20. Compare the first qualifying rank with rank 1 on distinct paired choices. Archived entry quotes and commission precede the subsequent midpoint and optional incremental cost. One-sided daily sign tests adjust across six filters. A training candidate needs ten non-tied days and positive edge. Human review requires ten holdout non-tied days, positive edge and mean and adjusted p below 0.05. The pricing gate compares frozen blend absolute errors with three components over at least ten complete days and 100 matched marks, requiring lower aggregate error and three adjusted daily tests below 0.05. Daily repeated evaluation and dependent sessions limit inference. Both gates are exploratory.

### 2026-12-14 · Paper simulator adapter and expiry metrics

The hosted boundary admits POST /dashboard/paper only with verified identity, paired owner, dashboard origin, JSON and X-Dashboard paper. The underlying generic paper POST routes remain blocked on the hosted site. The adapter delegates to the existing paper simulator and immutable owner ledger. Preview enforces the entered cent limit. Confirmation rechecks market hours, contract identity, quote freshness, sizes, price and maximum loss against the preview. Only Day verticals of 1–10 spreads are offered as immediate simulations with $0.65 per contract per leg. The 30-second preview is never an order. Repeating a confirmed identifier returns the same receipt. No Schwab order method is involved. Refresh spread P/L requests a new matching chain observation on demand and estimates liquidation at long bid minus short ask, incorporating both fees. Missing or expired evidence yields no estimate.

Worthless % uses the risk-neutral probability of zero intrinsic value at expiry. Use the lower call strike or higher put strike for both legs, using that contract's implied volatility, the configured rates and exchange-aware time. Credit spread maximum payoff shares that threshold. Debit spread maximum payoff requires the underlying to finish beyond the short strike in the profitable direction. A long standalone option expiring worthless loses its premium and has no displayed max-profit probability. These columns are distinct from net POP. Missing values display a dash.

### Discovery viewport and inference usage · 2026-12-14

Time Retrieved records browser receipt of a discovery snapshot in UTC. It remains constant when the Qwen review arrives or a pick leaves the rankings. Source observation times govern freshness. The rank grid, quote list, latest analysis and pick history have independent scroll areas. Picking a row adjusts only the internal table viewport. Expanded help and review sections and scroll offsets are restored on refresh.

The paired-owner GET /dashboard/operations?usage=true returns only active, capacity and waiting from the scheduler. Visible tabs sample every two seconds, without loading the research database or calling the model. Hidden tabs stop polling. Request concurrency covers this dashboard process including unattended jobs. It cannot measure GPU utilization or requests submitted directly to another server. Brief requests may fall between samples.

### In-session Discovery stream ownership

Navigation detaches one Discovery stream from the visible results. Its event reader, retry and review validation remain active alongside a separate optional Market Intelligence stream. Each new valid snapshot updates retained opportunities by contract identity. Only matching, unexpired Qwen reviews add picks. Repainting the latest review on return uses its existing snapshot ID to avoid duplicate counts. Session changes reapply scheduled filters to the retained ticker. Browser suspension or loss of connectivity can produce gaps without backfill.

### Automatic Qwen backfill · 2026-12-14

The single hosted research worker checks for missing historical evaluations on startup and periodically while enabled. A private mode-0600 backfill.sqlite under the QQQ research directory contains source cursors, normalized jobs, retries, invalid record keys and separately timestamped results. No application database schema change. Pause with the existing pause-ai marker. Indexing reads up to 40 closed five-minute slots and 100 paired-owner Discovery samples per pass. The current slot stays with the regular scheduler. Saved QQQ forecasts get analyst, risk and arbitration passes when the original review is missing. Missing quarter-hour regime reports use archived prices. Only earlier live decisions and outcomes known by the observation cutoff can enter memory. No new news or broker request is made for replay.

Discovery fallback samples receive a historical review of up to 25 saved ranked rows. The prompt includes strategy, rank, modeled net POP, expected net P/L and maximum loss. Account identifiers, contract identifiers, later marks and subsequent outcomes are excluded. New samples record review_source to distinguish Qwen abstentions or unsupported comparisons from missed inference. Older samples with no pick lack that provenance and are labeled accordingly. A unique source key and durable completion state prevent duplicate saved results. Interrupted inference can be repeated. Failures become eligible for retry after 60 seconds. Live jobs run first. The worker attempts one recovery at a time when the inference queue is idle. The AI Research panel shows counts and the latest 20 completed reviews.

## Discovery session prices · December 2026

The owner-only GET /dashboard/discovery-bars?sessions=true&symbol=QQQ adds prices and windows. The original response stays unchanged when sessions is omitted. Chart candles remain capped at 1,500. The shared cache uses up to seven days of validated same-symbol minute bars for 16 tickers. The visible Discovery chart checks at most once per minute during Eastern extended trading windows. Inactive views do not schedule additional session refreshes.

Last close uses the final completed regular minute with positive volume, a proxy for the official close. Premarket starts at 04:00 ET and stops at the scheduled open. After hours starts at the scheduled close, including early closes, and stops at 20:00 ET. The most recently started extended session of each type supplies its last completed positive-volume bar. Timestamps are bar end times. Overnight prints and unfinished minutes are excluded. Missing readings remain unavailable. Prices have no execution, decision or risk role.

## Discovery instrument lookup

Paired GET /dashboard/instrument accepts NDX, /NQ, /ES or an equity ticker. The browser maps $NDX and NDXP to NDX. Equity names use built-in labels or a bounded daily Schwab description cache. The endpoint issues no ticket references. Unknown names do not block the regular scanner.

Index minute history and the 32-strike chain use $NDX. Only verified PM-settled NDXP books enter the separate research table during regular hours. Expirations span today through the selected maximum. Each candidate uses the one-unit session scenario and its hard gates, including 15-second freshness and a two-second maximum leg skew. Discovery can tighten filters. The table sorts by expected net P/L per dollar of modeled loss. Qwen, the equity inspector and order tickets are unavailable in this view. The unattended worker still requires same-day contracts.

Futures roots request the existing shared sampler and plot mids for one dated contract. On missing current data, the view labels the last verified observation within five days, bounded to 900 samples. No proxy chains or futures option orders. The active instrument panel refreshes about every eight seconds while visible. Pause stops the panel. Off-hours prices are reference data.

## Discovery opportunity colors

On the live opportunity chart a dot represents the leading matching row at its scan time. Selecting another opportunity at that time changes the tracked row for that dot. Compare the strategy, expiration and exact contract symbols against each new frame, never the rank alone. Preserve historical figures and the selection ring. A missing current match or preview is gray. A matching row that falls below the current requirements, shows nonpositive modeled net P/L, exceeds the cost-adjusted risk or reward limits, or has adverse reversal or deterioration flags is pink. Pending or withheld reviews, incomplete checks and stabilized POP below the minimum are orange. Green indicates positive modeled net P/L with the available scan checks passed. It does not imply a model endorsement or a profitable outcome. Colors are display-only and cannot create or change an order. Standalone index and futures price panels have no opportunity markers.

## Schwab Holdings monitor diagnostics

The monitor reports fixed status categories on transitions. It retains no exception text in the report or diagnostic log. Missing positions, malformed lists, account mismatch, oversized inventory, transport failure, HTTP status and analysis failure remain distinct from a verified empty list. The diagnostic is available from the first regular monitoring cycle after startup if the paired owner has monitoring enabled. No extra account request is required. A failure still suppresses current guidance. The separate automatic paper view can continue updating.
