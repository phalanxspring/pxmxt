# Production readiness criteria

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

## Operational and statistical evidence

Software regression coverage is one acceptance dimension. Validate actual market data quality, realistic fills/fees, POP and EV calibration, historical strategy performance, independent risk checks, security, concurrency, resource limits, restore/recovery and human approval before any live execution.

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
