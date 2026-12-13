# Trading platform architecture
33 approved modular design: provider ingestion → quantitative engine → opportunity/position/research/risk reasoning → human approval → separate execution gateway (future proposal). 34–40 implement spreads, pricing, scanner, probability, expected value, ranking and portfolio models. 41–45 risk, stress, scenario comparison, concentration and monitoring. 46–62 persistence, change detection, alert lifecycle. 63–73 authenticated FastAPI and deployment. 74–85 Schwab adapter, OAuth, service and API. 86 revisits mathematical vs LLM responsibilities. No automatic execution; any future gateway requires separate approval design. Historical underlying bars alone cannot validate historical option fills. Risk-neutral POP is not empirical success probability.

## Current architecture at the recorded E.6 baseline

## Trading Platform Development Already Completed

### Application foundation

- Python application architecture.
- FastAPI backend.
- Pydantic validation and response schemas.
- SQLAlchemy database architecture.
- Alembic migrations.
- SQLite development persistence.
- PostgreSQL-compatible database design.
- Authentik bearer-token authentication.
- Cloudflare HTTPS connectivity.
- Existing systemd API service configuration.

### Market data architecture

- Provider-independent market data interfaces.
- Schwab market data provider.
- Schwab OAuth authentication.
- Token persistence.
- OAuth recovery safeguards.
- Underlying quote retrieval.
- Options chain retrieval.
- Historical underlying price retrieval.
- Market data normalization.
- Quote timestamp validation.
- Contract eligibility policies.
- Market data quality controls.
- Missing liquidity data handling.
- Stale and delayed data safeguards.
- Resource-bounded opportunity discovery.
- Opportunity discovery diagnostics.
- Authenticated market data API.
- Authenticated opportunity discovery API.

### Financial analytics

- Four vertical spread strategies.
- Standalone long and short option portfolio analytics.
- Black-Scholes option pricing.
- Delta, gamma, theta, vega, and rho.
- Implied volatility calculations.
- Implied volatility interpolation.
- Gross probability of profit.
- Net probability of profit.
- Expected value.
- Commission-adjusted trade economics.
- Commission-adjusted breakeven.
- Maximum profit and loss calculations.
- Return and risk/reward calculations.
- Opportunity ranking.
- Economic consistency validation.
- Numerical overflow safeguards.
- Financial valuation exception handling.
- Pricing and probability calculation optimizations.

### Portfolio and risk architecture

- Portfolio domain models.
- Open position models.
- Contract-aware option legs.
- Position-level financial risk.
- Portfolio-level financial risk.
- Defined-risk and unlimited-risk handling.
- Capital-at-risk calculations.
- Modeled buying-power requirements.
- Portfolio concentration.
- Portfolio Greek aggregation.
- Position Greek aggregation.
- Underlying Greek aggregation.
- Net Greek exposures.
- Gross Greek exposures.
- Portfolio risk limits.
- Underlying-specific risk limits.
- Position-specific risk limits.
- Risk configuration indexing.
- Risk check manifests.
- Risk check coverage validation.
- Structural unbounded-risk representation.
- Portfolio fingerprinting.
- Portfolio provenance validation.

### Monitoring architecture

- Portfolio risk monitoring.
- Alert severity classification.
- Alert categories.
- Alert change detection.
- Alert lifecycle tracking.
- Alert acknowledgment.
- Alert resolution.
- Monitoring snapshots.
- Persistent monitoring evidence.
- Historical observation provenance.
- Transactional monitoring persistence.
- Monitoring completeness.
- Explicit clearance evidence.
- Financial evaluation availability alerts.
- Expiration alerts.
- Monitoring timestamp consistency.
- Lifecycle chronology safeguards.
- Optimized historical lifecycle queries.
- Partial database indexes.
- Permanent regression coverage.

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

## Established Infrastructure

The project already includes substantial infrastructure development.

Existing infrastructure includes:

- Proxmox virtualization.
- Linux-based NASDAQ host.
- Virtual machines and LXC containers.
- Network infrastructure.
- OPNsense firewall infrastructure.
- AdGuard DNS services.
- Apache web services.
- Cloudflare Tunnel connectivity.
- Authentik identity management.
- HTTPS API exposure.
- YubiKey-related authentication infrastructure.
- Storage and backup infrastructure.
- Remote desktop infrastructure.
- Local LLM connectivity.
- Existing AI hardware and planned future AI hardware expansion.

The existing project documentation contains additional historical infrastructure details.

Review and verify the current configuration before making infrastructure changes. Do not assume every historical configuration remains active.
