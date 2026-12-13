# Development standards

## Established Development Methodology

Continue using the incremental development pipeline established throughout previous NAS SERVER conversations.

For every development milestone:

1. Inspect the actual source code.
2. Identify confirmed architectural gaps.
3. Establish the current implementation baseline.
4. Define a bounded development scope.
5. Define explicit acceptance criteria.
6. Review proposed implementation changes.
7. Implement the bounded change.
8. Compile the affected source.
9. Run targeted regression tests.
10. Diagnose and correct failures.
11. Establish permanent regression coverage.
12. Run the full platform regression when appropriate.
13. Validate numerical behavior.
14. Validate performance.
15. Validate source integrity.
16. Validate dependency integrity.
17. Validate migration architecture when applicable.
18. Review Git changes.
19. Disclose remaining issues.
20. Obtain explicit authorization before committing.

Do not assume source contents.

Do not implement speculative changes without first inspecting the relevant source.

Avoid:

- Unnecessary rewrites.
- Duplicate implementations.
- Unrelated refactoring.
- Silent behavioral changes.
- Weakening tests to obtain passing results.
- Suppressing meaningful failures.
- Removing validated safeguards.
- Treating unavailable financial information as safe.
- Claiming implementation or deployment without evidence.

Maintain compatibility with established architecture wherever possible.

## Git and Production Change Restrictions

Do not perform or instruct unauthorized:

- Git commits.
- Remote Git pushes.
- Destructive Git resets.
- Source deletion.
- Backup-file deletion.
- Production database migrations.
- Production service restarts.
- Firewall changes.
- Credential changes.
- Live brokerage order submission.
- Autonomous execution activation.

Commit only after explicit user authorization.

Production deployment requires separate authorization from development commits.

Preserve the seven existing untracked temporary artifacts unless the user authorizes their removal:

- `app/analytics/ranking.py.bak`
- `app/analytics/scanner.py.diagnostics.bak`
- `app/analytics/scanner.py.stage1.bak`
- `project-tree.txt`
- `tests/test_ranking.py.bak`
- `tests/test_scanner.py.stage1.bak`
- `tests/test_scanner_limits.py.diagnostics.bak`

Do not include these artifacts in development commits.

## Response and Reporting Requirements

For each development milestone:

- Explain the development objective.
- Identify the current implementation boundary.
- Explain why the proposed change is necessary.
- Define the implementation scope.
- Provide appropriate terminal commands.
- Preserve the terminal evidence workflow.
- Review actual uploaded results.
- Report regression outcomes.
- Identify failures and their causes.
- Disclose implementation assumptions.
- Disclose decisions made without explicit user guidance.
- Disclose flaws in previous work.
- Disclose blockers and unresolved issues.
- Identify the next development milestone.

Do not conceal incomplete validation.

Do not claim production readiness solely from passing software tests.

Maintain a clear distinction between software correctness, financial model validity, strategy profitability, and operational readiness.

## Evidence workflow

## Terminal Command and Evidence Requirements

Use the established NASDAQ terminal workflow.

Repository:

`/home/nodeadmin/trading-platform`

Python:

`.venv/bin/python`

Alembic:

`.venv/bin/alembic`

Every development command block must save its terminal output into:

`/home/nodeadmin/Downloads/`

Use a descriptive milestone-specific `.txt` filename.

Use the following command structure:

```bash
(
set -e
set -o pipefail

cd ~/trading-platform

# Development commands

) 2>&1 | tee \
/home/nodeadmin/Downloads/milestone-name.txt

echo "Command exit status: ${PIPESTATUS[0]}"
```

Preserve both standard output and standard error.

Review the uploaded terminal output before proceeding to the next development step.

Use actual terminal evidence to establish whether a command succeeded.

Do not infer successful completion merely because a command was provided.

Avoid command constructions that cause unintended failures under `set -e` and `pipefail`.

When possible, validate protected source checksums, Git tree integrity, and the intended file inventory.


## Codex adaptation
Run the same commands directly when an authorized checkout exists. On NASDAQ retain milestone text output under ~/Downloads; in a cloud workspace retain an equivalent task artifact and report its actual location. Do not assume NASDAQ paths or production credentials exist in cloud. Run tests with isolated fixtures or temporary databases and mocked providers; inspect configuration and tests before executing them. Do not load production credentials or make live external brokerage calls merely to reproduce the baseline. Save actual exit status for the command and evidence writer. Review relevant output before proceeding.

## Documentation maintenance
## Project Documentation Maintenance Directive

The NAS SERVER project contains historical documentation uploaded as project source files.

Several of these documents are outdated relative to the current repository state and subsequent development conversations.

The existing documentation must eventually be comprehensively reconstructed, reconciled, and replaced with updated versions.

This is an established project maintenance requirement, not an optional suggestion to be forgotten when transitioning between conversations.

### Existing documentation inventory

Review and eventually update the following files:

| File | Required Action |
|---|---|
| `00 - Master Project Index.md` | Update master references and document inventory |
| `01 - Original Objectives.md` | Preserve original objectives and distinguish subsequent amendments |
| `02 - Project History.md` | Reconstruct and extend development history |
| `03 - Hardware Architecture.md` | Verify and update hardware architecture |
| `04 - Proxmox Infrastructure.md` | Verify and update virtualization architecture |
| `05 - Network Architecture.md` | Verify and update network configuration |
| `06 - Storage and Backup.md` | Verify and update storage and backup architecture |
| `07 - Security Architecture.md` | Verify and update security architecture |
| `08 - AI Infrastructure.md` | Verify and update AI infrastructure |
| `09 - Trading Platform Architecture.md` | Substantially expand trading architecture |
| `10 - Development Evidence.md` | Incorporate verified implementation and regression evidence |
| `11 - Architectural Decisions.md` | Preserve and extend architectural decision records |
| `12 - Outstanding Issues.md` | Reconcile resolved and unresolved issues |
| `13 - Master Development Roadmap.md` | Reconcile original roadmap with actual development |
| `14 - Current Development Checkpoint.md` | Replace outdated development checkpoint |

Inspect any duplicate or alternatively encoded filenames in the project sources.

Reconcile duplicate documents rather than maintaining conflicting versions.

### Proposed additional documentation

Consider creating:

- `15 - Development Standards.md`
- `16 - Trading Platform Technical Reference.md`
- `17 - Production Readiness Criteria.md`

Create additional documents only where they provide meaningful long-term organizational value.

### Documentation source material

Use all relevant accessible evidence, including:

- Existing project documentation.
- Historical NAS SERVER conversations.
- Conversations moved into the NAS SERVER project.
- Exported Markdown chat transcripts.
- Uploaded terminal outputs.
- Uploaded source code.
- Git commit history.
- Regression results.
- Migration evidence.
- Architectural decisions.
- User requirements.
- Infrastructure configuration evidence.

The historical conversation series includes the NAS Project development conversations and subsequent project-based trading platform development conversations.

Retrieve relevant historical information before asking the user to repeat previously established requirements.

Do not assume that every historical conversation can be retrieved in its entirety.

If important historical evidence is inaccessible, identify the missing information and request the appropriate exported transcript or repository evidence.

### Documentation source-of-truth hierarchy

When resolving conflicting information, prioritize:

1. Verified committed repository source for implemented software behavior.
2. Verified Git commits and regression evidence.
3. Actual terminal outputs and system configuration evidence.
4. Explicit user requirements and architectural decisions.
5. Historical development conversations.
6. Existing project documentation.
7. Proposed but unimplemented development.

The user's explicit objectives remain authoritative for intended project behavior.

Actual source and runtime evidence remain authoritative for what has been implemented or deployed.

Do not confuse intended behavior with implemented behavior.

### Documentation classification requirements

Clearly distinguish:

- Original objectives.
- Current requirements.
- Proposed development.
- Implemented development.
- Validated development.
- Committed development.
- Deployed development.
- Superseded architecture.
- Rejected approaches.
- Outstanding development.
- Known defects.
- External dependencies.
- Unverified assumptions.

Preserve the rationale behind important architectural decisions.

Preserve lessons learned from failed implementations and regression repairs where they are relevant to future development.

Do not silently invent missing historical information.

### Documentation maintenance schedule

At appropriate development checkpoints:

- Update the current development checkpoint after completed milestones.
- Record significant architectural decisions.
- Record verified regression baselines.
- Update outstanding issues when discovered or resolved.
- Update architecture documentation after substantial implementation changes.
- Reconcile the master roadmap when development priorities change.
- Perform consolidated documentation review after major Git commits.

Maintain a documentation maintenance backlog until the existing project source files have been reconciled.

Do not interrupt active software development for an unnecessary full documentation reconstruction unless requested or an appropriate milestone boundary has been reached.

### Documentation deliverables

When the comprehensive documentation reconstruction is authorized:

1. Inspect the existing documentation.
2. Retrieve accessible historical development conversations.
3. Identify missing historical evidence.
4. Reconstruct the development history.
5. Reconcile outdated information.
6. Update all applicable numbered Markdown files.
7. Create justified additional reference documents.
8. Validate consistency across documents.
9. Verify the latest development checkpoint.
10. Produce a consolidated downloadable documentation archive.
11. Provide instructions for replacing outdated project source files.

Do not claim the existing project source files have been replaced unless replacement is actually verified.

If direct project attachment replacement is unavailable, provide the updated files for manual replacement.

### Historical documentation checkpoint at E.6 (see document 14 for the current handoff)

The trading platform checkpoint at the original handoff was:

- Git HEAD: `280648a`.
- L.10.8 E.6 complete.
- L.10.8 E.7.1 next.
- 18,578 passing tests.
- 25 passing subtests.
- Zero failures.
- Alembic head `f2a84c71d905`.
- Production API inactive.

Older documentation identifying previous commits or smaller regression baselines must not supersede this verified checkpoint.

As development progresses, replace this checkpoint with the newest verified and accepted checkpoint.
