# Managed QQQ policies from December 31, 2026

Only the three managed simulations change. Operational QQQ and NDX, fixed-horizon comparisons, risk gates, low maintenance, protective exits and the live order lock remain separate. The scanner uses the exchange session date. No additional market subscription is needed.

Each eligible style gets a shortlist of up to three distinct eligible candidates by modeled net expiry EV, then lower risk and cost, then contract identity. IDs start at one within each list. Zero is an explicit skip. These are independent policies on the same opportunity set, not independent statistical samples.

* Primary gets a local Qwen comparison call with modeled net metrics, qualifying prior Primary results matched by regime and risk band, and earlier operational execution history.
* Control takes the largest strictly positive modeled net EV or abstains. Repricing must still produce positive modeled EV. No model vote determines its selection.
* Challenger gets a separate local Qwen comparison using historical displayed liquidity analogues, available futures changes, 5/15-minute reversal context, candidate IV and execution history. Missing live flow means no Challenger review. Missing individual inputs are unknown. Directional features are advisory. Neither model can bypass the deterministic execution gates.

Both reviews share the existing local scheduler and an evidence deadline of 12 seconds from the freshest shortlisted input, capped at the slot and entry cutoffs. Each selection still expires independently at 15 seconds from its oldest input. Review failure never becomes a vote. The decisions share one simulated submission clock and can all expire under model load. Pause controls still apply. The ten managed contract slots reserve 22 of 32 for operational use. Priority rotates by scan when legs differ. Existing holdings always retain their subscriptions.

Cases keep the existing schema. Ranked rows encode arm-specific signatures and a versioned menu with selected IDs in the existing JSON fields. Earlier rows retain their original interpretation. Run python -m review.managed_agreement YYYY-MM-DD after a completed scan to check signals locally. No credentials or broker calls are needed.

In Paper orders, expand the QQQ comparison and Managed QQQ portfolios. The selected period and strategy show complete and differing decisions, settled split P/L and differences versus Control. A settled split requires at least one closed simulation and every other policy closed or explicitly skipped. Blocked, unpriced, open and unresolved outcomes are excluded. Legacy shared-candidate missed/avoided amounts exclude ranked cases. No causality or future profitability can be inferred from these comparisons. A session may legitimately generate no entries.
