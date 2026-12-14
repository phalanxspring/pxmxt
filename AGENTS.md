# NAS SERVER — Trading platform development instructions

Repository: phalanxspring/pxmxt. The existing NASDAQ checkout is /home/nodeadmin/trading-platform. Work in the actual authorized checkout; cloud paths can differ.

## Read first
- [Project context index](docs/nas-server/00-master-project-index.md)
- [Current checkpoint](docs/nas-server/14-current-development-checkpoint.md)
- [Development standards](docs/nas-server/15-development-standards.md)
- [Roadmap](docs/nas-server/13-master-development-roadmap.md)
- [Current audit task](docs/nas-server/18-next-task-e7-1.md) while E.7.1 is active.
Read relevant architecture, decisions and requirements before changing code. Verified source and runtime evidence determine implementation status; user objectives determine intended behavior. Check the current branch, commit, ancestry, diff and tests before work. Do not reset to an older baseline. A documentation-only commit may follow the accepted software baseline.

## Current handoff
L.15 is in progress with the dashboard, archived portfolio risk, ticker lookup and paper-only vertical tickets. See documents 10, 12, 14 and 16 for tests, limitations and next steps.

Last recorded accepted software baseline: 280648a (L.10.8 E.6); 18,578 passing tests, 25 passing subtests, 0 failures, 2 dependency warnings; Alembic head f2a84c71d905. The owner accepted E.7.1 and requested integration and continued development. E.7.2 through E.7.4 were published in 6d6464a. Consult document 10 for later milestones. See documents 10 and 14 for working-tree evidence. Verify the actual checkout and any later acceptance before continuing.

## Engineering rules
- Inspect actual code and tests; define bounded objectives and acceptance criteria, reuse established architecture, preserve legacy callers, and avoid unrelated refactors or duplicate implementations.
- Use existing dependency configuration and Python environment. Reproduce the baseline in isolated test storage with mocked external providers. Run targeted tests and full regression when appropriate, verify migration graph and performance when relevant, inspect diffs and document actual results and limitations.
- Preserve deterministic financial mathematics, risk gates, provenance, UTC and exchange-local expiry semantics, historical/current observation distinction, monitoring completeness and explicit clearance. Unavailable data is never a successful current financial evaluation. Support all eight options strategies, 0–7 DTE and longer durations. Prioritize high-probability income opportunities; validate financial and operational assumptions independently. AI must not override deterministic risk gates.
- Maintain project context documents after accepted milestones. Preserve historical evidence and update checkpoint, roadmap and unresolved issues based on verified results.

## Authorization and environment boundaries
- User authorization is required for Git commits, pushes, merges, destructive resets/deletion, backup removal, credential changes, firewall changes, production database migrations, service restarts and live brokerage execution. Development approval alone is not production authorization. Preserve all seven untracked backup artifacts listed in development standards; never stage them.
- Do not expose credentials, tokens, secret files, production data or private keys in logs, Git or cloud task artifacts. Verify test settings before running tests. Avoid production DB access, live brokerage calls and production services during ordinary development.
- Save terminal evidence to ~/Downloads/<milestone>.txt on NASDAQ, or an equivalent task artifact in cloud. Record exit status and distinguish actual evidence from proposals. Report assumptions, limitations, failed tests and remaining work. Ask for approval at the established commit/deployment boundary.
