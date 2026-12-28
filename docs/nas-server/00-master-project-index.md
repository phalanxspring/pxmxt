# NAS SERVER — Codex project context

Repository: phalanxspring/pxmxt. Local NASDAQ checkout: /home/nodeadmin/trading-platform.

Maintained December 13, 2026. Start with 14-current-development-checkpoint.md, 15-development-standards.md and 18-next-task-e7-1.md. Use 01 for requirements, 09 and 16 for architecture, 11 for decisions, 12 for backlog, 13 for roadmap and 17 for operational readiness. Files 02–08 and 10 retain historical source evidence and infrastructure context.

## Source reconciliation
- Latest master continuation directive supplies E.6 acceptance and next milestone. Older checkpoint 5197f78 is historical.
- Duplicate encoded history and development evidence source files were byte-identical and consolidated.
- Earlier numbered documents were preserved or combined with the late directive. This is a documentation handoff from available evidence, not an exhaustive reconstruction of missing transcripts.
- Historical scripts and raw economic diagnostics were excluded from this documentation package. The committed repository is authoritative for code; original sources remain available for targeted history investigation.
- No production credentials, token files, databases, or executable installation scripts are included. Historical links are references; do not assume access to them.
- See 14 for what has and has not been verified. See 15 for continued documentation maintenance.

## Document inventory
- [01-original-objectives.md](01-original-objectives.md)
- [02-project-history.md](02-project-history.md)
- [03-hardware-architecture.md](03-hardware-architecture.md)
- [04-proxmox-infrastructure.md](04-proxmox-infrastructure.md)
- [05-network-architecture.md](05-network-architecture.md)
- [06-storage-and-backup.md](06-storage-and-backup.md)
- [07-security-architecture.md](07-security-architecture.md)
- [08-ai-infrastructure.md](08-ai-infrastructure.md)
- [09-trading-platform-architecture.md](09-trading-platform-architecture.md)
- [10-development-evidence.md](10-development-evidence.md)
- [11-architectural-decisions.md](11-architectural-decisions.md)
- [12-outstanding-issues.md](12-outstanding-issues.md)
- [13-master-development-roadmap.md](13-master-development-roadmap.md)
- [14-current-development-checkpoint.md](14-current-development-checkpoint.md)
- [15-development-standards.md](15-development-standards.md)
- [16-trading-platform-technical-reference.md](16-trading-platform-technical-reference.md)
- [17-production-readiness-criteria.md](17-production-readiness-criteria.md)
- [18-next-task-e7-1.md](18-next-task-e7-1.md)
- [19-execution-research.md](19-execution-research.md)
- [20-automatic-paper.md](20-automatic-paper.md)
- [21-qqq-flow-comparison.md](21-qqq-flow-comparison.md)
- [22-managed-qqq-study.md](22-managed-qqq-study.md)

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
