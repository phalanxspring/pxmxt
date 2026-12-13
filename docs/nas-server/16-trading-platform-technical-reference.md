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
