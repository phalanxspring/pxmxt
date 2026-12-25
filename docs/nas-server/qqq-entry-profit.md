# QQQ entry profitability

## Discovery

The paired dashboard's current QQQ vertical inspector shows the scan's quantity and cost scenario. The original option premiums already cross the bid and ask. Start with gross P/L and charge the greater of configured commission or $0.65 per contract per leg, plus one cent per share per leg in assumed slippage and any other configured fixed charges. For one standard spread that is normally $3.30 to open. Estimated round-trip friction uses both opening and closing commissions and slippage. Actual exit prices and later ticket edits are outside the estimate.

Adjusted maximum profit G and maximum loss L give reward/risk G/L. The number of maximum wins required to offset one maximum loss is the ceiling of L/G. G/(G+L) is the failure fraction at break-even in a simplified all-or-nothing scenario. Partial payoffs make that fraction unsuitable as an actual failure forecast. The inspector separately shows the modeled expected P/L after entry costs.

Wait when adjusted risk exceeds the scan limit, the payout misses the user's reward floor, modeled expected P/L is nonpositive or qualified historical outcomes imply a nonpositive payoff. Existing restrictions still apply. Among passing candidates the dashboard prioritizes management fit, then cost-adjusted expected return on risk. A compact per-rank summary goes to the local Qwen comparison when enabled. A vetoed pick is withheld regardless of model support. Live POP, server scan ranks and order policy are unchanged. Low maintenance remains the default.

## Retrospective study

After hours, read at most 190 completed QQQ sample dates. Use existing verified closes, excluding missing or disagreeing prices. Store the owner-only study in entry-profit-v1.sqlite. Refresh on a changed session size, last slot or close value. As with the exit study, source rewrites that preserve these keys require separate recomputation.

Each quarter hour consider the archived top 25, keeping only eligible same-day verticals with at least 60% original modeled net POP, standard contracts, displayed entry size, short leg not ITM, a positive maximum net payoff and risk up to $500 after entry costs. Use one spread and expiration intrinsic value less the opening cost. Ignore exercise fees, early liquidation and assignment. This population differs from the exit study, which selected a single initial candidate before examining DTE.

Compare the first eligible row, first clearing 20% reward/risk, best positive adjusted expected return on risk above that floor and the same selection with a historical veto. Abstentions are zero per decision and excluded from the per-trade average. These are overlapping research opportunities, not a portfolio simulation. Historical results reconstruct prior session closes, without evidence of exactly when each close first became available. Only dates before a decision contribute to its historical profile. The worker updates profiles after evaluating the entire day.

## Failure evidence

Use the first eligible observation per session, strategy and contract pair. Group by strategy, modeled POP decile and net reward/risk band below 20%, 20–50%, 50–100% or 100% and higher. Give each session equal weight. Nonpositive P/L counts as failure. Scale positive outcomes by maximum gain and negative outcomes by maximum loss. Apply the conditional average fractions to current G and L, weighted by observed success and failure rates. Require 30 unique cases across 20 sessions for a veto. Smaller samples are informational only. This threshold limits early influence and does not ensure statistical independence or profitability. No historical veto applies to longer expirations.

The report and tests are separate from live execution, user fills and model training. Validation evidence is stored privately under ~/Downloads/QQQ-entry.
