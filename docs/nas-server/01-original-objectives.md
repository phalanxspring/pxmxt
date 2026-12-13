# Original objectives
- Full Windows disk imaging to dedicated NAS storage, independent of website data (1–5).
- Replace BE3500 routing with OPNsense while retaining Wi-Fi 7 access point (9–15).
- Local Debian desktop and hardware-key authentication (16–24).
- More PCIe lanes for NICs, bifurcated NVMe and AI accelerators (29–32).
- Develop local inference on gaming PC, then migrate to EPYC/MI100 (32–34).
- Modular options analysis and position management, explicit human approval, Python quantitative authority and separate LLM reasoning (33, 86).
- Support debit and credit verticals; prioritize high probability income trades (36).
The initial project before conversation 1 is unavailable. These are recovered requirements, not an exhaustive original specification.

## Current project requirements (December 2026)

## Overall Project Objectives

The NAS SERVER project encompasses the development and integration of a privately operated computing, storage, networking, security, artificial intelligence, and financial analytics infrastructure.

The trading platform is intended to become a comprehensive, locally controlled, AI-assisted financial research, portfolio management, risk monitoring, and potentially brokerage execution platform.

The platform should ultimately support:

- Reliable market data acquisition.
- Options opportunity discovery.
- Deterministic financial calculations.
- Probability-of-profit analysis.
- Commission-adjusted trade economics.
- Expected-value analysis.
- Portfolio-aware opportunity ranking.
- Portfolio management.
- Financial risk monitoring.
- Market intelligence.
- AI-assisted analysis.
- Historical strategy validation.
- Live observation and forward testing.
- An authenticated user-facing dashboard.
- Simulated execution.
- Separately authorized brokerage execution.

Financial calculations and risk controls must remain deterministic, independently testable, and authoritative.

Artificial intelligence must supplement financial analysis rather than replace mathematical validation or override risk safeguards.

## Trading Strategy Requirements

Prioritize high-probability income opportunities, particularly credit spreads, while supporting all eight intended options strategies:

### Standalone options

1. Long call.
2. Long put.
3. Short call.
4. Short put.

### Vertical spreads

5. Bull put spread.
6. Bear call spread.
7. Bull call spread.
8. Bear put spread.

### Expiration requirements

The platform must comprehensively support 0–7 DTE options, including:

- Same-day expiration.
- Fractional intraday valuation.
- Accurate remaining-time calculations.
- Intraday gamma and theta exposure.
- Exchange-local trading dates.
- Timezone-aware UTC timestamps.
- Exchange calendars.
- Market holidays.
- Early market closures.
- Daylight saving time transitions.
- Minimum remaining trading-time restrictions.
- Expiration proximity monitoring.
- Expiration crossing diagnostics.
- Exercise and assignment reconciliation.
- Broker settlement reconciliation.

Longer-duration options must remain supported.

Do not design the platform exclusively around credit spreads or exclusively around 0DTE options.

Uncovered short-option exposure must be subject to separate, explicitly configured risk controls.

Do not treat a modeled expiration payoff as confirmed brokerage settlement.

Do not silently remove expired positions.
