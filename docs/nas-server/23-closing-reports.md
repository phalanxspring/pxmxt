# Closing reports and Qwen performance

Open Paper orders → End-of-day reports · Qwen performance. Select an Eastern trading date and a lookback of 5, 20, 60 or 120 sessions ending on that date. Refresh to pick up newly archived dates. The private GET /dashboard/closing-reports accepts an optional day. Unknown dates return 404. The owner pairing and no-store response policy apply.

The enabled historical worker observes its disk reserve and freezes one local snapshot per exchange session at least 45 minutes after the scheduled NYSE close, including short days. The owner-only closing-reports-v1.sqlite archive sits alongside the research ledgers. It can catch up from the first available local evidence, newest first. Dates with no activity remain visible. A snapshot reflects records available when saved. Late reviews and corrections do not rewrite it. Older dates are reconstructed summaries and cannot recover prior chat text or historical integration receipts. Readiness on the capture day shows the latest observed responses and remaining eligibility gaps for the next session. A receipt alone cannot establish that a decision changed.

Scheduled QQQ Qwen picks are compared with scanner rank one for the same review, requiring both net midpoint marks from the immediately following five-minute slot before or at close. Retrospective reviews, abstentions and unmatched picks contribute no returns. The daily lines show means. Window and half-window differences use totals divided by matched review counts. Strategy labels describe the Qwen choice. Selection bias, correlated reviews and market conditions limit inference. This series uses modeled commission and does not estimate executable fills.

Automatic simulated exits, matched fixed horizons and managed portfolio results are separate. Their totals must not be added. No account or manual fills are included. No changes to live execution, decision weights, inference requests, collection permissions or the recurring chat report.

## Adaptive stops and recovery

In Paper orders, open Adaptive stops & recovery. The paired GET /dashboard/paper-session with recovery=true and inclusive Eastern start and end dates accepts 1–90 calendar days. The default covers 30 days. Update refreshes the study on demand. Changing the cap or price observation switches between precomputed scenarios. No broker or inference requests are needed.

Operational covers QQQ and NDX. Primary, Control and Challenger are separate QQQ simulations. For each arm compare the recorded 25% protective stop with 30%, 35% and 40% caps. Preserve other exits and stops already past the cap. For eligible stops, use archived QQQ leg quotes after the recorded exit, crossing the spread and counting opening costs, exit impact and fees once. Stop on the first non-improving mark, break-even or better, cap breach or first observation 15–20 minutes after exit. The delayed comparison uses the next available mark within 30 minutes. Observations end 15 minutes before the scheduled session close. Gaps can conceal earlier losses or recoveries.

An extended hold blocks overlapping entries in the same portfolio, symbol and strategy. Count those trades only in the original denominator. A missing required mark, including an unsupported NDX extension, excludes that observation from both sides. Open positions are shown separately. A missing exit may also hide an overlap. Results describe the observed subset, with no replacement trades or feedback into active exits, ranking or execution. Compare win rates in percentage points. Overall recorded totals include all closed trades even when replay coverage is partial.

## QQQ profitability and Qwen decisions

Paper orders offers a read-only single-session study via the paired paper-session GET with the profitability date parameter. It uses existing QQQ records and no external requests. Select a strategy or all strategies. Management defaults, orders, eligibility, sizing, rankings and Qwen prompts are unchanged.

- Reward tests use signal net maximum gain divided by modeled maximum loss at 22%, 25% and 35% floors. Unbounded gains have no ratio.
- Cost tests cap estimated round-trip cost at 25%, 50% or 75% of the original net target. Recorded net results already include costs.
- Direction tests reject moves against the strategy exceeding 0.10% since the sample three five-minute slots earlier in the same session. Missing history is unknown. The combined scenario requires direction, 22% reward and 50% cost checks.
- Target tests extend original profit triggers below 45% or 60% of modeled net maximum gain, keeping the protective stop. Use the first qualifying later archived leg cross or a time exit at 15–20 minutes, bounded by the session close minus 15 minutes. Count costs once. Skip overlapping entries for the same strategy and invent no replacements. Missing observations exclude the original from both comparable totals. An unknown exit could hide an overlap. Five-minute sampling cannot detect every intervening stop or guarantee fills.
- The separate fixed-horizon study benchmarks all fully matched quant candidates against each saved Qwen review. Use the same opening and closing observations for each arm. Missing decisions or prices never count as skips. Include-all is a selection benchmark without capacity constraints. Compare per-trade results alongside totals because abstaining more can reduce losses. The result measures selection on this sample, without retraining or attributing causality.

Thresholds explored on December 28 are retrospective. Confirm on unseen sessions before any changes to active policy.

## Four-model scorecard

Paper orders → Shadow models · Net profitability and qualification. The signed-in
paired owner can request GET /dashboard/shadow-scorecard. The server reads only a
bounded private aggregate. Missing publication shows an awaiting-close state.
Bad schema or inconsistent progress produces an unavailable message. The browser
retains portfolio, lookback and daily study choices while navigating in the same
page. Reopen or refresh after publication. No automatic polling or order action.

After saving the dated private close JSON described in document 25, run
`umask 077` and `.venv/bin/python -m review.publish_scorecard YYYY-MM-DD`
from the repository using the completed NYSE date. This atomically replaces
~/Downloads/QQQ-scorecard/dashboard.json. Check the through date, missing
sessions and per-variant totals against the private closing study. No raw
positions, recommendations, identifiers or market data are served. A late
archive correction requires republishing through the latest completed date.

## Paper research

Open Paper orders → Paper research · Rejections, partial fills and scenarios.
After the exchange close and the final recorder batch, from the repository run

```bash
umask 077
.venv/bin/python -m review.paper_lab ~/.local/share/pxmxt-paper/qqq-research YYYY-MM-DD
```

Use the completed Eastern date. An atomic private report is published under
~/Downloads/QQQ-scorecard/lab. The paired GET /dashboard/paper-lab accepts
an optional day. It serves only the latest 366 published dates. No raw quotes,
account records or broker credentials are sent to the browser. Verify current
date, scan coverage, closed cases and unresolved counts against the ledgers.
The UI retains date, ticker, portfolio and scenario controls in page memory.
Refresh after publication. Report generation does not run in the dashboard.
