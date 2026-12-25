# QQQ order-flow evidence and paper comparisons

## L.1041–1050 and L.1051–1060

Classification reliability is the share of matched windows with at least 60% of traded volume assigned to a side at the touch, reported as a count and denominator. Show retrospective Qwen coverage concerns separately. The denominator includes valid market windows even if model review is pending. This measures coverage, not correctness.

Use only prior completed dates. Join each five-minute SIP summary to the QQQ bar ending at that instant and the bar beginning then. Exclude missing bars. Compare the last displayed imbalance to the current Nasdaq book in three bands (below −0.20, within ±0.20, above +0.20), splitting spreads at $0.015. Choose the closest snapshot per date within one hour Eastern, earlier on ties, with at least 12 dates. Nasdaq and SIP liquidity differ. No live aggressor side is inferred. Reject stream context older than 15 seconds. New data invalidate the local archive cache.

## L.1061–1070 and L.1071–1080

Record next five-minute up and down counts, average basis points, opposite moves following an absolute five-minute move of at least five basis points, and strong pressure alignment at absolute imbalance above 0.25 among classified cases. Reversals use the prior SIP trade-price move and following QQQ bar return. The directional model is experimental. For fresh /NQ and /ES changes spanning 5–30 seconds, compare both signs against non-neutral QQQ displayed imbalance. Missing legs or neutral books give unknown agreement. The horizons differ.

## L.1081–1090 and L.1091–1100

Fresh paired-owner QQQ Discovery reviews and the primary low-maintenance QQQ paper decision receive classification counts, concern counts and futures agreement only. Use this to discount unreliable flow evidence. Inspect supplied context in Calculations. No change to numerical POP, EV, model weights, portfolio limits, NDX decisions, manual receipts or execution permissions. The existing historical spread diagnostic continues to require actual matched evidence.

## L.1101–1110

After the primary paper decision commits, compare up to two extra Qwen 14B calls on the same metrics and priors. The control omits the new context. The directional challenger gets the full experimental context. Only responses before the next five-minute slot qualify. Auxiliary calls cannot create, replace or close a position. Store only local research evidence in qqq-flow-pairs-v1.sqlite. Missing controls, pending valuations and unpriced candidates are separate. The challenger uses frozen observations, without claiming contemporaneous execution.

Score each candidate independently in the next two scheduled five-minute snapshots at crossed prices with the existing per-side size and width allowance plus $0.65 per leg each way. Require both observations for every comparison, even for skips. A skip contributes zero. This fixed-horizon sensitivity study does not reproduce managed exits, position overlap limits or actual fills. Report matched counts and simulated net dollar differences by strategy over up to 20 recorded dates. The directional comparison uses its own matched subset. Do not add these outcomes to paper P/L. Shared dates and overlapping exposures limit independence.

## L.1111–1120

Historical Replay → QQQ order flow shows the comparison and a rolling walk-forward diagnostic. On each date, compute smoothed next-bar up frequency (up count + 1 divided by count + 2) from matched earlier days, compared with all earlier windows using the same smoothing. Brier score is mean squared probability error. Lower is better. This test concerns equity direction, not option profit. Recompute as archives change. No automatic promotion or retraining.

On December 25, 2026, 736 of 760 windows had matching bars. Five March dates and two shortened sessions lacked bars in the local QQQ history. Among 544 qualifying predictions on 159 dates, the pattern model scored 0.25768 versus 0.25270 for the baseline. Directional estimates remain isolated. Verify live availability, model responses and strategy outcomes prospectively before considering changes.
