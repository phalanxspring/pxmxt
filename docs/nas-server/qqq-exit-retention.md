# QQQ profit retention and exit optimization

The owner-only Historical Replay view compares archived verticals. It does not send orders, change paper fills, train Qwen, or reweight live rankings. Low maintenance remains the default.

## Selection and clocks

After hours the opt-in research service processes one completed session per iteration from the most recent 190 archived dates. The private exit-retention-v1.sqlite file stores sampled paths separately from paper receipts. Changed scan counts or final slots trigger a rebuild. Source corrections that preserve both require a separate recomputation. Close evidence is rechecked when the report opens. A missing or conflicting QQQ closing price leaves settlement unresolved.

Take one frozen first eligible ranking per quarter hour using the futures study's 60% POP and $500 loss screens. Require a standard QQQ vertical with displayed size, compatible legs, an out-of-the-money or at-the-money short, positive profit potential and maximum loss within $500 after entry costs. Skip an invalid selection without searching lower ranks. A research candidate need not meet live Discovery's reward-to-risk or positive-expectancy requirements. This is a study of archived rankings. Positions overlap and cannot be added up as portfolio returns.

## Exit rules

1. Close after 15, 30 or 60 minutes in the same regular session. Use only the requested slot within 30 seconds. The existing historical replay rejects missing or incompatible legs, inadequate size, invalid quotes, expiry and short-leg assignment exposure.
2. Check 25%, 50% or 75% of maximum net expiration profit every five minutes on entry day. Use the first observed executable net P/L at or above the threshold. Wait through missing observations and model expiration if no hit is observed. The separate no-gap view excludes paths with an unverified mark before exit. It cannot establish what happened between observations.
3. Hold to expiration using the local underlying close and intrinsic value, including opening costs only. No early assignment, pin risk, exercise fees, liquidation, or after-hours movement is simulated. In-the-money shorts can exclude timed exits while still having a modeled expiration outcome.

Use one spread, paying ask and selling at bid with $0.65 per contract and one cent per share slippage per traded side. One vertical therefore incurs $3.30 at entry and another $3.30 at a simulated close, plus the quoted spread. Profit and loss are rounded in cents.

## Interpreting results

The default table uses the same entries for every rule. The all-available table uses different coverage and pairs each rule only with matching expiration outcomes for its mean difference. Wins saved and missed count changes between positive and nonpositive P/L. Retention is the sum of nonnegative expiration P/L capped at the best positive sampled net exit per settled case divided by the sum of those peaks. It is descriptive, not a realizable perfect-timing exit.

The walk-forward comparison uses only 0 DTE cases with all rule outcomes. For each new session it requires 20 previous comparable entries across at least five prior sessions. Choose the largest average daily advantage over expiration using equal session weights. Break ties in this order — hold, 25%, 50%, 75%, 60 minutes, 30 minutes, 15 minutes. Evaluate on the following day without using it to select that day's rule. This is an exploratory out-of-sample estimate and never promotes an exit rule automatically.

## Validation

Use isolated pytest storage and the Firefox browser harness. Compare opening and terminal cash flows independently, including losses and unscorable entries. Verify paired coverage, missing quotes, time isolation and authenticated access. Evidence is private under ~/Downloads/QQQ-exit on NASDAQ.
