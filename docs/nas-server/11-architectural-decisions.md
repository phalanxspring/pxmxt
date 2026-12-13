# Architectural decisions
Accepted: OPNsense plus existing AP (9–10); x1 console GPU acceptable and pci=noats persistence requested (9); local inference first, EPYC migration later (33); modular Python/LLM separation (33,86); prioritize income trades while supporting other verticals (36); existing Authentik and HTTPS tunnel (66); Schwab provider integration (74). Proposed, not established: PostgreSQL/TimescaleDB, Redis, separate production inference VM, automated data ingestion, dashboard and approval-based execution gateway (33). Preserve SQLite implementation until migration is explicitly planned. Do not conflate future proposals with deployed services.

## Current requirements and decisions carried forward
- Deterministic Python valuation, risk and eligibility policies are authoritative. AI provides contextual reasoning, never overrides a failed risk gate.
- All eight options strategies and 0–7 DTE plus longer durations are required; standalone opportunity discovery is still pending.
- Use shared exchange-local expiration timing, UTC normalization and fractional intraday valuation; modeled expiration and broker settlement are distinct.
- Maintain persistent, transactional alert lifecycle, completeness, explicit clearance evidence, provenance and financial availability.
- Exact alert identity includes scope and position identity; preserve historical observation timestamps and freshness semantics.
- SQLite development persistence and PostgreSQL-compatible design are established. Live PostgreSQL, actual production migration state, and deployment require independent validation.
- GitHub now provides repository synchronization, with local and cloud Codex as possible development environments. Git commits, pushes, merges and deployment still require user authorization.
