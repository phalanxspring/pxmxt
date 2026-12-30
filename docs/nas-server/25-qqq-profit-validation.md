# QQQ profitability research and Discovery replay

First offline increment for L.1251–1800. The ranges are work packages. None is a claim that all experiments are validated. Default policy remains Low maintenance. The deployed Qwen 14B stays unchanged. No service imports this review package. No service restart, scheduler, inference, data subscription, risk change, database migration or execution permission is part of this release.

## Run after hours

Use a local directory holding completed simulation ledgers. Keep derived files private and outside Git. Use an end date before today in New York. Missing ledgers are unavailable. Dates are Eastern and inclusive.

```bash
umask 077
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
nice -n 15 .venv/bin/python -m review.qqq_edge "$ROOT" "$START" "$END" > "$OUT/completed.json"
nice -n 15 .venv/bin/python -m review.qqq_scenarios "$ROOT" "$START" "$END" > "$OUT/QQQ-Replay.html"
node review/check_replay.cjs "$OUT/QQQ-Replay.html"
```

Only pass trusted locally generated reports to the Node test harness. The viewer embeds historical case data, works offline and contains no order action. Opening cash includes twice the recorded opening cost estimate. Time and IV controls use European Black–Scholes with zero carry. Each additional cent per contract per side is one dollar per leg per side. Historical outcomes are already net and never repriced by the controls. The stress table uses terminal Monte Carlo paths with mean entry leg IV, fixed parameters and seed. It is illustrative. It does not reconstruct executable spread fills or exercise behavior. Missing opening assumptions exclude a case from the viewer.

## Ordered delivery and evidence gates

1. **L.1251–1300**. Calculate net expectancy, profit factor, net per $100 modeled risk, worst decile, realized drawdown and counts. Operational QQQ and three synchronized arms remain separate. Closed trades include flats in win rate. Peak risk covers closed trades only. Invalid, open and unresolved observations are counted separately. Next reconcile missing fills and add intratrade excursions.
2. **L.1401–1450**. Entry and exit latency and signed drift have independent sample counts. Stress adverse fills by 1, 2 and 5 extra cents per leg on each crossing. These are sensitivities, not measured market impact. Partial fills, competing size and complex-book priority need better execution evidence.
3. **L.1551–1650**. Compare archived Qwen decisions with include-all on matched fixed-horizon observations. Never add them to managed P/L. The delta includes abstention and ignores capacity. Eight matched feature variants need synchronized future decisions. Managed net-positive labels train a pooled Beta-binomial estimate and existing boosted stumps. Pinball regression targets lower-quartile net return per dollar at risk. Fit only earlier dates within each portfolio, most recent 500 records, minimum 20 comparable strategy closes on ten dates. The gate permits scoring only. Report Brier, log loss, quantile coverage and fixed-rule ablations. No same-day training. Expiry POP has a different endpoint. Exploratory 95% intervals resample circular five-session blocks of observed dates after 20 dates. No correction for multiple searches yet. Sparse coverage cannot support promotion.
4. **L.1301–1400**. Research-only regimes adapter combines existing HMM, GARCH, HAR and tail estimator with a scalar Kalman return filter. It requires ordered daily input and is tested on synthetic dates. Connecting timestamped history to replay, evaluating similar sessions and fitting change points remain open.
5. **L.1451–1550**. Report observed competing exit fractions on closed cases and peak concurrent modeled risk per portfolio. Integrate recovery paths, censoring, Greek stress, correlated positions and margin before using these for allocation.
6. **L.1651–1700**. Compare predeclared positive EV and positive prior plus EV filters with all eligible historical fills, no substitutions. Future optimization requires nested time splits, untouched test sessions and correction for repeated searches. Reinforcement learning remains deferred until state, action, fill and counterfactual evidence are adequate.
7. **L.1701–1800**. Standalone black and red scenario preview with time, IV and slippage sliders, curve, matrix, portfolio comparison and scenario audit. Next add authenticated read-only integration, preserved selections, complete rejected-candidate lineage, accessibility and browser regression. Retain existing inspection and chart behavior.

No threshold above authorizes changing any portfolio. Require prospective independent sessions, net advantage after execution stress, uncertainty bounds, documented failures and explicit review before considering a policy change.

## Completed-session execution audit

Run offline with a private output directory. The approved data cutoff is December 29, 2026.

```bash
umask 077
d=~/Downloads/QQQ-1251-followup
mkdir -p "$d"
.venv/bin/python -m review.qqq_audit ~/.local/share/pxmxt-paper/qqq-research 2026-12-01 2026-12-29 > "$d/study.json"
.venv/bin/python -m review.qqq_costs "$d/study.json" > "$d/QQQ-Execution.html"
node review/check_costs.cjs "$d/QQQ-Execution.html"
```

- Compare recorded signed cash, initial cost, final cost and net against both saved books. Require displayed size, positive two-sided prices, synchronized legs and quotes by fill time. Separate midpoint, half-spread per crossing, per-leg fees and simulator impact. Drift is already reflected in book prices. The slider scales impact only. Reconciliation checks simulator arithmetic and cannot verify real fills.
- Use only opening cost estimates in forecast features. Missing estimates exclude a forecast while realized receipts stay in the ledger.
- Compare the three managed arms on common cases with a close or explicit skip in every arm. The skip contributes zero. Separate avoided losses and missed gains from other differences. Capacity and prior decisions select this subset. Neither these deltas nor the fixed-horizon study replace total managed results.
- Require complete regular-session five-minute grids. Compare the prefix before each signal slot to twenty closest earlier sessions of equal length by standardized return, three-bar momentum and range. Measure the underlying closing price against a median and empirical 10th–90th percentile interval. Repeated entries can share observations. This historical reconstruction lacks as-of revision provenance. Separate terminal shocks sum per-trade hypothetical expiry payoffs for analog-eligible entries at fixed relative moves with opening friction estimates. They do not model a feasible concurrent portfolio.
- For protective stops, use the first available synchronized crossing in a full subsequent five-minute slot ending within fifteen minutes, before same-strategy reentry or the scheduled wind-down. Report available marks separately. Incomplete paths cannot establish maximum recovery, execution, or the benefit of changing stops.

Outstanding work includes missing-signal lineage, competing liquidity, intratrade paths, joint risk, independent validation and authenticated dashboard integration. No app imports the offline viewer or changes trading settings.

## Signal and entry-cost replay

Run `python -m review.qqq_gates "$ROOT" 2026-12-01 2026-12-29 > "$OUT/gates.json"` using the project environment and private output directory. The cutoff is fixed at December 29, 2026. The study reads completed QQQ simulation ledgers and does not export settings.

- Link by portfolio, exchange date, strategy and slot. Count saved signal states separately from closed receipts. Expirations and failed rechecks have no assumed return. A scan blocked before insertion has no signal row and is outside this denominator. The saved state does not identify which individual recheck failed.
- Verify instrument sides, signal-to-entry cash drift, quote timing, leg synchronization, crossed prices, recorded costs and trigger-to-exit drift. Invalid evidence is excluded and counted. Opening information can be used for a simulated fill-time veto only. Actual exit prices, latency and slippage are outcomes.
- Estimate the cost of reversing the opening fill immediately at the same book by adding the full bid/ask width in dollars across all legs to twice the opening fee and modeled impact. This is a screening estimate. Recorded net already includes execution costs. Never subtract the estimate or signed drift from it again.
- Compare all verified closes against a positive terminal EV at decision or entry, two or more displayed contracts on both sides, immediate unwind cost below the stop, cost at most half the target, and cost below the stop after adding one cent per leg per side. Combined requires the last two conditions and displayed depth. Terminal EV and managed exit P/L have different endpoints.
- Report retained and omitted trades, avoided losses, missed gains, net return, stressed net and break-even additional cents per leg per side. Negative break-even values mean a cost reduction would be required. No retained observations means unavailable. Group by day and strategy within each portfolio. Never pool overlapping portfolios as independent evidence.
- These exploratory thresholds were selected after viewing aggregate outcomes. The replay holds fills and exits fixed, with no replacements, queue priority, dynamic stops or capital reuse. Test on untouched dates and measure realistic spread execution before considering promotion. Low maintenance and all operational behavior stay unchanged.

## Fill timing and delayed mark coverage

Run `python -m review.qqq_delay "$ROOT" 2026-12-01 2026-12-29 > "$OUT/timing.json"` in the existing environment. Default mode uses only saved paper receipts and signals. The optional `--books` argument reads existing one-second QQQ option observations when authorized. No network requests, inference or deployment.

Timing rows group completed trades by side, source and observed delay. A receipt contributes to several overlapping groups. Positive drift is adverse. Entry drift compares signed signal cash with actual simulated opening cash, excluding fee changes. Exit drift compares trigger net with closing net, including changing modeled impact. These descriptive differences already affect net results. They do not isolate a causal latency effect. Missing or inconsistent signal and receipt evidence excludes a close and increments the invalid count.

For each side independently, wait one, three or five seconds after the recorded fill and look for the first complete subsequent capture second in a four-second window. Stop before the recorded exit trigger or entry cutoff for entry marks, and before the next observed same-strategy entry or regular close for exit marks. Require all legs in one capture, quote timestamps after the delay, at most 250 ms apart, positive two-sided size and uncrossed prices. Use the existing simulator impact and commission assumptions. Report change in signed cash after costs only on the same trades observed at all three delays. Windows can overlap. Missing common samples leave no estimate.

The recorder samples up to six selected QQQ option contracts. It cannot reconstruct queue position or simultaneous complex-order execution. Coverage distinguishes missing seconds, absent contracts, partial books, rejected quotes and short windows. No carry-forward or imputation. Results are conditional marks holding the opposite side fixed. A different order time could change every subsequent decision.

## Paper Level One observation archive

The hosted regular-session flow worker now observes the current paper Feed cache independently once a second. It uses the existing union of pending and open operational QQQ/NDXP legs and the primary, control and challenger QQQ legs. Contract symbols are deduplicated. No portfolio identifiers, accounts, orders or model inputs are copied. Reconstruct membership from the local simulation ledgers. Existing subscription selection, 32-contract ceiling, fallback polling and decision rules are unchanged. Coverage starts after subscription and ends at removal. If the union exceeds capacity, the existing selector can omit managed legs. Poll-only periods and disconnects cannot be filled from the stream.

The private paper-levelone-v1.sqlite seconds table stores second, actual capture time, valid Level One quotes and missing reasons. Values are source time, bid, ask, bid size and ask size. Feed merges incremental updates. Require explicit real-time status, source age under one second, uncrossed positive prices and positive sizes. No per-field freshness claim. Missing reasons cover subscribed symbols only. Empty samples can mean an idle subscription. Gaps can occur during reconnects, storage failures, disk reserve protection or shutdown. Writes run outside the event loop in ten-sample batches with a final drain, 30-day pruning on writes and the existing 5 GiB reserve. The six-contract depth archive remains separate.

For authorized completed local dates use the offline timing command with `--paper-books` instead of `--books`. This selects only the new Level One archive for QQQ. Never substitute depth or polling rows. The QQQ replay does not score NDXP. Exit delays after unsubscribe are censored unless another portfolio still needs the contract. Verify missingness and paired coverage before comparing execution costs. This release supplies no new inputs to Qwen, rankings or the execution simulator.

## Cost buffers and observed exit paths

Use the project virtual environment with a private output directory outside Git. This research reads QQQ archives and simulated decisions through December 29, 2026 only. It introduces no runtime model, broker, dashboard or policy hooks.

```bash
umask 077
python -m review.qqq_paths "$ROOT" 2026-12-01 2026-12-29 > "$OUT/results.json"
python -m review.qqq_paths "$ROOT" 2026-12-01 2026-12-29 --report > "$OUT/QQQ-paths.md"
```

1. Entry study. Compare recorded fills, the half-target cost ceiling and a more conservative buffered ceiling. The last requires at least two displayed on both sides of each leg. The estimated immediate reversal cost plus one extra cent per contract per side must fit within half the profit target and below the stop. This is a simulated fill-time decision. Existing net results already include modeled costs. Stressed P/L deducts only the extra cent per contract per side. Peak risk sums overlapping modeled losses among closed positions, with exits sorted before simultaneous entries. It does not estimate broker margin. A skipped fill never creates a replacement trade.
2. Exit study. Examine synchronized, sized QQQ five-minute chain marks strictly after opening and before the original exit trigger. Exclude the opening slot. Calculate executable-side marks with simulator costs and record the sampled best and worst. Neither is a continuous excursion. Test the first observed half-target gain, a decline to half of a sampled peak after reaching half target, and a loss reaching half the stop. Each alternative needs a fresh mark in the immediately following slot before the original trigger. Skip gaps without trying a later trigger. The three rules overlap. Missing short or rapidly moving paths can systematically favor a rule. These conditional deltas cannot be applied to whole-portfolio P/L or used as guaranteed fill prices.
3. Context. Measure each pre-signal range relative to the 80th percentile of 20–60 earlier equal-length session prefixes. At least three complete bars are required. Wide days split by agreement between opening direction and the most recent three-bar movement. The reversal label describes observed movement only. Missing history stays unknown. Group saved managed outcomes by the same prefix, requiring explicit skips or completed results in all arms for matched deltas.
4. Validation. These are exploratory cases chosen after earlier archive reviews. The five-session block interval requires at least 20 distinct verified fill dates. It includes dates where the filter skipped all verified fills but excludes dates with no verified baseline fill. It is not an independent test. Require untouched sessions, measured missingness, alternative-fill evidence and selection-bias review before promotion. Do not aggregate P/L across overlapping portfolios.

Next validate with timed Level One quotes on separately authorized completed sessions. Compare trigger coverage, loss tails and net P/L against unmodified controls. Broader regime validation, true competing liquidity, multiple-testing controls, adaptive allocation, Qwen integration and authenticated UI remain open.

## One-second QQQ stop replay

Run only on authorized, completed sessions using the local paper recorder and simulation ledgers. The command returns aggregate JSON without identifiers, does not contact any provider and does not write to the ledgers.

```bash
umask 077
nice -n 15 .venv/bin/python -m review.qqq_seconds "$ROOT" "$START" "$END" > "$OUT/stops.json"
```

- Each independent portfolio uses verified QQQ receipts. A missing paper archive, absent ledger, unlinked receipt, invalid quote, missing second, absent leg and source skew are distinguished. No substitutions from the six-contract depth archive. The series starts in the next whole second after simulated entry and stops before the recorded exit trigger. No extension beyond the original stop can be inferred.
- Mark on the executable side of each leg with the original simulated opening cash, opening costs, closing fees and modeled impact. Require a fresh source timestamp after entry on each leg, age under one second, source skew at most 250 ms, positive size and uncrossed prices. This is a sampled mark. It does not guarantee a complex order could fill.
- The fixed comparator triggers at half the original loss threshold. Confirmation needs two consecutive half-stop breaches. The adaptive threshold uses half the original loss threshold plus twice the median absolute dollar change over up to 30 prior observed one-second changes, after five changes. Cap it at 80% of the original loss threshold. The profit lock arms after half the target and triggers on losing half the observed peak. All four trigger at or before an observed original stop breach. A missing second or gap above 1.5 seconds resets history and confirmation.
- For each first observed trigger, require both source updates strictly after capture plus 0.25, 1, 3 or 5 seconds. Use the first qualifying sample within two further seconds. Delays can share an observation. A 250 ms scenario is a minimum latency bound on one-second data. Report all priced cases and a common subset across delays. Missing results remain null. Deltas compare to the original recorded managed exit. Stress charges the alternative exit one extra cent per contract leg.
- The separate one-second rule comparison excludes any path with missing or invalid seconds or an unpriced trigger in any variant. A rule with no trigger on a complete observed path retains the recorded exit. After 20 eligible dates, compare up to 60 previous eligible dates per portfolio. Require 20 prior triggers on ten dates for a candidate and a positive lower endpoint of the five-day block bootstrap interval for mean stressed daily dollar improvement. Select the highest lower endpoint or leave the baseline unchanged. Report the next date separately. The current date never trains that selection.
- The comparison is exploratory. Complete-case selection, irregular gaps between eligible dates, overlapping portfolios, multiple rule comparisons and sample loss near rapid exits can bias results. A winning rule here has no authority to alter the dashboard or Qwen. Require independent forward validation across regimes and missingness review before considering policy changes.

## Thirty-minute QQQ forecast and execution scoring

Run `python -m review.qqq_forecast "$ROOT" "$START" "$END" > "$OUT/forecast.json"` privately using the project environment. START and END apply to simulated receipts. Price validation uses up to 274 preceding calendar days plus END. The authorized cutoff is December 29, 2026. No model calls, prompts, runtime imports or policy changes.

- Compare the next six five-minute bars after at least six completed regular-session bars. Require the same calendar session length and time offset, 60–120 earlier dates, 20 nearest prefixes by standardized opening return, three-bar momentum, range and recent realized volatility. Exclude incomplete grids. Historical reconstructions lack as-of revision provenance.
- Volatility means the square root of summed squared five-minute log returns over the next half hour in basis points, without annualization. Compare median neighbor prediction against same-time historical median and persistence by mean absolute error. Reversal means touching the session opening price within the next half hour when absolute log movement from the open is at least 0.001. Compare the neighbor touch rate shrunk toward ten baseline observations against all prior paths rescaled to today's distance from the open. Use squared probability error. Calibration bins are pooled in 20 percentage point bands. Losses average within date then across dates. Positive baseline-minus-model differences indicate improvement. Exploratory intervals resample five-session blocks, not independent overlapping windows.
- Replay verified QQQ bear call and bull put receipts separately per portfolio. This measures a deterministic overlay on filled selections only. It cannot recover unfilled or skipped alternatives, change Qwen weights or identify the effect of Qwen alone. For an out-of-the-money short strike, cost score equals one minus estimated immediate liquidation cost with one extra cent per leg each way divided by the profit target. Volatility score additionally subtracts the shortfall of directional strike distance relative to forecast volatility, capped at one. Combined score discounts the remaining distance buffer by the larger of neighbor strike touch frequency or adverse opening-price reversal probability. Scores are exploratory indices, not probabilities. At or beyond strike all scores are minus one.
- Keep at most one positive score per slot. Report no result for empty selections. Separately force one choice per multi-candidate slot solely to compare ranking on identical observations. Entry quotes may be asynchronous across alternatives. This is a retrospective diagnostic and cannot serve as an executable backtest. Stress subtracts one additional cent per leg on both sides from recorded net. Retain the existing policy until independent net improvement, missingness review, and explicit authorization.

## Matched context and portfolio risk lab

These offline tools accept previously authorized local archives ending no later than December 29, 2026. Keep all inputs and outputs private. No application imports or trading hooks.

```bash
umask 077
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
nice -n 15 python -m review.qqq_context "$ROOT" "$END" > "$OUT/context.json"
nice -n 15 python -m review.qqq_allocation "$ROOT" "$START" "$END" > "$OUT/risk.json"
python -m review.qqq_risk_view "$OUT/context.json" "$OUT/risk.json" > "$OUT/QQQ-Risk.html"
node review/check_risk.cjs "$OUT/QQQ-Risk.html"
```

Run the Node harness only on trusted local outputs. Each matched forecast uses identical earlier dates and QQQ inputs in both arms. The extra inputs are the advancing share, median and dispersion of 15-minute log changes for at least 100 non-QQQ basket names, or two dated futures changes at aligned completed boundaries, or both. Require four contiguous closing observations for each feature. Pair selection reuses prior-session volume thresholds and source availability. Never forward-fill missing futures. Archive availability, vendor mix and a retrospectively selected basket can bias comparisons. Intervals use the previous five-session block method on paired daily loss differences. They are exploratory, unadjusted for testing several variants. Insufficient dates leave intervals absent.

Replay each simulation separately in recorded entry order. Release capital only when an accepted position has closed. Compare fixed overlapping risk budgets of $500, $750 and $1,000 with variants that reduce the remaining budget by negative cumulative realized daily net and reject a joint modeled loss above 75% of that budget. Profits cannot increase the original limit. Each accepted entry is a snapshot using the latest candidate's reference spot for all active contracts, original individual IVs, remaining time, European zero-carry pricing and twice the opening cost estimate. Shock spot together by ±1% and ±2%, adding five IV points on shocked paths. Report peak absolute net delta, gamma, vega per volatility point, stressed loss and gross modeled risk across accepted entries. The gross risk proxy is not broker margin. No continuous portfolio monitoring, early exercise, collateral offsets, changed opportunity set or replacement trades are implied.

The offline viewer compares retained fills, gross and stress rejections, recorded net and extra friction. The extra cent per leg each way affects P/L only. The displayed win rate and drawdown remain the unmodified cost case. No policies are promoted.

## Remaining evidence and integration work

- L.1251–1450 requires prospective time-aligned fill coverage, partial and competing fills, and market-regime validation on previously unseen sessions. The one-second archive cannot recover historical missing legs or guarantee complex-book executions.
- L.1451–1650 requires matched adaptive exits, actual margin evidence and prospective decision variants. Saved Qwen choices cannot reconstruct omitted candidate outcomes or identify causal improvements in model quality.
- L.1651–1700 requires independent nested validation, correction for multiple comparisons and a defensible counterfactual dataset before adaptive allocation or reinforcement learning.
- L.1701–1800 remains an offline UI. Authenticated integration, full rejected-candidate lineage, accessibility checks and live dashboard regression need a separate approved release. No service or policy change is part of this study.

## Post-close one-second reconciliation

Run only for an authorized session in the project environment, with private output storage.

```bash
umask 077
python -m review.paper_close "$ROOT" "$DAY" > "$OUT/close-$DAY.json"
```

This is a separate offline reader. The exchange calendar must identify a session and its scheduled close must have passed by one minute, including short sessions. Existing historical study cutoffs still apply to their original commands. No writes to the dashboard archive, inference, order actions or policy exports. A scheduled chat reconciliation may invoke this reader without changing the hosted app.

The operational summary combines QQQ and NDX using NDXP option identities only for NDX. Its symbols section breaks down both ticker groups within the operational simulation. Primary, control and challenger are independent QQQ portfolios. Reconcile closed count, recorded net, wins and coverage with ledger totals before interpreting matched cases. Missing archives and absent ledgers have explicit status. Empty results or absent samples cannot establish zero impact.

For each ticker or managed arm, execution holds the other side fixed and reports entry or exit drift on common 1, 3 and 5 second delayed marks. Never add these estimates to each other or to stop results. For each stop alternative report trigger count, unpriced triggers at one second and matched net change after modeled costs. Compare the same trades across delays via matched_delays. Stressed change adds one extra cent per exit contract leg. Stop replay cannot infer later recovery after the original exit trigger. The 250 ms scenario is a minimum latency on one-second captures. Missing data near rapid exits and after unsubscribe can bias the priced subset. Keep previous five-minute recovery comparisons separate.

## Continuous four-model shadow service

The independent pxmxt-shadow user service runs a pinned release of review.shadow_engine. It receives the existing research archive directory and a separate private output directory. It never imports the hosted application entry point. Its systemd unit allows only local Unix sockets, caps CPU at 30% of one core and memory at 640 MiB, runs at nice 15 and loads no broker or model credentials. An audit hook rejects non-read-only SQLite opens and outbound calls. Source reads use mode=ro with a short timeout. Results are private atomic JSON files under ~/.local/share/pxmxt-shadow/results with a 5 GiB free-space reserve. No research signals are sent to Qwen, the paper worker, order routes or risk controls. No training, broker subscriptions, dashboard restarts or configuration changes are required.

The service checks the exchange calendar, warms history before open and polls existing local archives about every 15 seconds during regular hours. This is observation of recorded samples, not a 15-second trading loop. After close it refreshes for one hour to allow final ledger updates. On restart it recomputes the current session from available evidence. The status file is status.json and per-date snapshots are YYYY-MM-DD.json. Check timestamp freshness, errors, invalid counts, coverage and archive_through. A running process alone does not establish usable market coverage.

1. Volatility. Use the existing nearest-session estimator with up to 120 prior equal-length complete grids from the latest 150 historical dates. The current-session proxy uses fresh five-minute QQQ snapshot midpoints and sampled range, starting after seven consecutive observations including a session reference. Forecast the next 30 minutes and compare to the same-time baseline after six more consecutive changes. This proxy differs from OHLC validation. Do not assume the historical error improvement transfers.
2. Execution. Record cost-to-target scores, half-target and buffered entry comparisons using observed filled selections only. Costs include the observed reversal width, opening friction twice and one cent per leg each way for stress. No skipped candidates or alternative fills are fabricated.
3. Stops. Replay the separate one-second Level One archive up to each original exit trigger, or the observation boundary for an open position. Report qualified triggers on active paths, then comparable net results after close. Missing, stale and invalid legs remain gaps. Coverage and delayed marks are conditional, not realized broker fills.
4. Allocation. Compare fixed and loss-adjusted $500, $750 and $1,000 overlap limits separately per portfolio. Sum adverse joint scenarios by underlying, never mix QQQ and NDXP spot prices. Unresolved positions continue consuming modeled capital. Excluded trade outcomes are not recycled into the portfolio.

Operational QQQ and NDXP share one experiment. Primary, control and challenger QQQ portfolios stay separate. Daily reconstruction may include earlier observations after a worker restart. It is not proof that a score was available before a paper order. No promotion is authorized. The standard hosted dashboard and authenticated report archive do not read these files. Reconcile them privately with the closing study before considering a future UI release.

## Private four-model scorecard

Use the private aggregate JSON from review.paper_close for each completed session,
named close-YYYY-MM-DD.json. Generate a standalone viewer from a bounded date range
(up to 367 calendar dates) as the unprivileged research user. Start with the first
forward session and use an exchange-local end date. Never commit generated files.

```bash
umask 077
mkdir -p ~/Downloads/QQQ-scorecard
.venv/bin/python -m review.shadow_scorecard ~/.local/share/pxmxt-shadow/results \
  ~/Downloads/QQQ-close-replay 2026-12-30 2026-12-30 > ~/Downloads/QQQ-scorecard/QQQ-Scorecard.html
```

Only completed NYSE sessions with a snapshot at least one minute past close can
contribute. Inspect daily gaps before reading averages. Reconciliation checks
counts, net and wins against the separate close calculation on the same ledgers.
It does not prove receipt identity or independent fills. The stop study also
matches the one-second triggered subset and rejects missing trigger fills.
A no-trigger session supplies no stop effect. Gaps within sampled paths remain
possible. Forecast error uses the available scored midpoint paths, not broker fills.
A session with no accepted trades under a filter contributes zero dollars only
when the recorded portfolio has closed trades and the filter skipped them all.

The review flag is a conservative research screen. Require a matched observation
every session in the range, at least 20 sessions, and a positive lower bound on
mean improvement using the exploratory five-session circular block bootstrap.
For money comparisons also require positive alternative net and positive total
stressed change. No correction for multiple comparisons. Inspect independent
forward evidence and missing paths before considering any promotion. The private
viewer has no network calls or link to strategy settings.

## L.1701–1800 dashboard checkpoint

Document 23 covers the paired scorecard publisher and panel. The dashboard
uses a rolling 20-trading-session review window independently of the selected
P/L period. The standalone viewer still uses its entire selected period.
Each policy and portfolio is assessed separately. Volatility is shared across
portfolios. More needed equals 20 minus consecutive matched sessions ending
on the latest report. Missing sessions and no-trigger outcomes interrupt the
streak. A full window is necessary but does not guarantee review. Positive
net, stress and uncertainty criteria still apply. Only the final unpriced
forecast whose 30-minute horizon ends exactly at close is omitted because
regular midpoint slots stop five minutes before close. Missing prices on
earlier issued forecasts still invalidate that day's volatility score.

This completes authenticated aggregate scorecard integration only. Rejected
candidate lineage before shortlist selection cannot be reconstructed from
aggregate scan counts. Full scenario controls and prospective decision
variants remain separate work. Preserve forward validation, margin, fill
quality and multiple-search requirements above. Do not promote any policy
from dashboard flags.

## L.1651–1700 fixed forward replication check

Run `.venv/bin/python -m review.shadow_forward` privately from the checkout.
It reads the validated closing scorecard only. Save results outside Git with
umask 077. This optional offline analysis never updates dashboard thresholds.
Use the 80 NYSE dates beginning 2026-12-30. Initial 20 sessions and the next
10 replication sessions must separately improve net, stressed differences
and absolute alternative profitability for a dollar comparison. Volatility
instead requires lower average daily MAE. Evaluate the final 50 sessions once,
only after the last closing report. Missing required days invalidate a series.
No skipping forward, optimizing the horizon or dropping sparse series from
the 25-test family. Run before the rolling source archive drops the anchor.

For each final paired series, use all 1024 sign assignments of ten consecutive
five-session block sums. Count ties in the upper tail and use Holm adjustment
across the 25 one-sided tests. Missing series contribute p=1. The exploratory
screen requires adjusted p at most 0.05 and passing all three stages. Block
sign symmetry and independence between blocks are assumptions, not established
market properties. Daily dashboard visibility and later revisions prevent a
claim of blinded validation. Keep the rules fixed and treat any edited policy
as a new experiment. This is not nested hyperparameter optimization or
authorization to trade. The first 80 sessions cannot yet be evaluated.

## Screening, package liquidity and scenario integration

The post-decision observer runs after the operational scan transaction commits.
It stores only normalized QQQ or NDX screening inputs, timestamp, shortlist
leg identities and include/skip decisions. File limits are 2,048 contracts,
256 KiB per symbol/slot and the shared disk reserve. On capture it prunes
expired five-minute slots after 30 days. If collection stops, pruning resumes
on the next capture. No extra subscriptions. Capture failure cannot change
selection. Missing historical inputs are not reconstructed from later quotes.

Reapply the scanner offline. Require matching slot, symbol, selections and
ledger strategy names. Show first failing checks for screened packages, book
exclusions, qualified runners-up and the operational signal disposition.
Count per scan, not unique lifetime opportunities. Pre-normalization vendor
exclusions are outside this sample. Managed states are read separately from
cases and signals. No hypothetical profit is assigned to a skipped opportunity.

The closing study compares independent 1, 3 and 5 package requests, with
zero or one contract ahead on each displayed leg. Use only validated closed
paper receipts. Replay chronologically within each arm and size assumption.
Wait 250 ms after decision or exit trigger, stop at the recorded fill or
15 seconds, whichever comes first. Respect the entry cutoff and session close.
Require every leg sampled less than one second old with at most 250 ms skew.
Cross the correct side and consume the minimum available complete packages.
Charge the existing fee and impact estimate per package. Within an arm and
assumption, previously consumed size at a given contract, side and price
remains unavailable for that session unless displayed size grows. This is
deliberately conservative. Queue priority, replenishment, complex-book
liquidity and actual exchanges' fills cannot be inferred from Level One.
No-entry counts include gaps and sub-second fills missed by the recorder.
Omit the entire trade from matched net when any opened units lack exits.
Control net scales the recorded unit result by the same matched quantity.
Larger sizes do not pass through live or simulated buying-power gates.

The paired panel uses validated one-package receipts. Spot comes from the
stored reference, time remaining from the scheduled close, and IVs from the
stored legs. European zero-carry pricing switches to intrinsic at expiration.
The parallel IV shift has a 0.1% floor. Additional cents are per contract
per side and supplement twice the modeled opening cost. The slider estimates
never rewrite receipts or scores. Use document 23 for publication. Compare
coverage before interpreting net differences. No prospective paper policy
change or evidence of realized improvement follows from these studies.

## L.1651–1700 nested entry-filter study

Run privately with umask 077 and the existing completed QQQ simulation root.

```bash
.venv/bin/python -m review.qqq_nested "$ROOT" 2026-12-28 2026-12-29 > "$OUT/nested.json"
```

The command only accepts completed dates through 2026-12-29. It checks the
entered signal, timestamps, identities, entry and exit cash, modeled costs,
trigger and net against each receipt. Missing links, pending signals and
unresolved trades exclude that portfolio date. Invalid ledger rows block
the portfolio. Operational results cover only QQQ. The three managed arms
overlap and are not additive. The signal fields available for filtering are
strategy, positive net EV and whether the stated target exceeds estimated
round-trip cost plus one extra cent per leg per side. Costs are not deducted
twice. Realized results and entry books are not signal features.

Descriptive results compare recorded fills, positive EV and the cost buffer.
The same-count control uses the exact expected net from randomly retaining
the same number of trades per date and leg count without replacement. The
activity effect is that expectation less recorded total net. The selection
effect is filtered net less that expectation. These are accounting contrasts,
not causal estimates. They do not match risk, time, capital usage or strategy.
No trades means cash, without evidence of superior selection. A positive
selection effect can coexist with a loss. Net divided by contract sides gives
signed headroom in extra cents per side. Drawdown is measured at day ends.

For the separate nested experiment freeze the start date in advance. Use
20 consecutive exchange sessions and two chronological inner checks (10
prior then 5 validation, 15 prior then 5 validation). The additional prior
rule requires 20 earlier trades on ten dates in the strategy and positive
net after one cent of extra friction per leg per side. Compare all, positive
EV, cost buffer, prior and prior plus buffer. Maximize stressed net with
strictly positive results in both inner checks, resolving ties by listed
order. Otherwise hold cash. Refit the prior on the full 20 dates and freeze
the choice for the next five sessions. Advance five dates, never overlap
outer tests or compress missing days. Missing or empty dates block a fold.
Report observed net, adverse 1/2/5-cent sensitivities, skipped gains and
avoided losses. Intervals are exploratory five-day block bootstraps of daily
differences after 20 outer observations, without search correction. Existing
fixed forward replication is a separate experiment. No replacement orders,
unseen alternative outcomes or strategy promotion are inferred.

The available two-session window supports descriptive reconciliation only.
The date restriction must be revisited with permission before a prospective
run on newer ledgers. Synthetic leakage and gap tests verify the machinery,
not its predictive performance. No service imports this offline study.

## L.1301–1650 forward regime, decision and execution checks

Run once per completed Eastern session after the closing archive flush. From
2026-12-30 onward the authorized closing task uses the following command.

```bash
umask 077
.venv/bin/python -m review.qqq_forward_cost ~/.local/share/pxmxt-paper/qqq-research \
  ~/Downloads/QQQ-forward-cost YYYY-MM-DD
```

Check for a dated file before running. Preserve the first report. Inspect
missing inputs separately and never overwrite used history. Training uses
up to 20 prior published forward reports created before the target open.
The historical December 28–29 check is separate and cannot train this model.
No service imports these modules. No live allocation, Qwen prompts, trading
rules, quote subscriptions or risk settings change.

For each complete QQQ grid use the last six completed five-minute bars before
the decision slot. Compare absolute 30-minute log return with the root sum
of squared log changes to identify rising, falling or range conditions.
Compare realized variation with the prior same-slot median to split elevated
and quiet periods. Use the last 60 complete historical sessions, at least
40 same-slot observations with forward outcomes, and five matching peers.
Predict next half-hour realized volatility with the median and reversal
probability with a smoothed frequency. Reversal means opposite signed return,
not a closing loss. Evaluate both against same-time history on identical
points. Lower MAE and Brier scores are better. Weight sessions equally and
use exploratory five-day block intervals. Adjacent horizons overlap.
A late bar archive leaves regimes unknown, never inferred from later bars.
This is an as-of reconstruction from completed archives. Vendor revisions
and the original availability of bars are not verified. Do not infer that
a retrospective label was present in the Qwen prompt.

Compare managed arms only on shared cases where every arm explicitly skipped
or has a verified close for the same legs. Count the first disqualifying
state per case. A skipped policy holds cash. Busy, missing or blocked actions
do not become skips. Report divergence from Control and net after another
cent per leg per side. Overlap, capacity and selection bias limit inference.
Separately evaluate hypothetical cost-buffer, quiet-only and calibrated
subsets of existing QQQ fills. No replacements or profits on unseen trades.

For each arm separately, group decision-to-fill and trigger-to-exit latency
by source and delay (up to one second, up to three seconds, longer). Positive
drift means adverse dollars per leg. Quote cross-checks require a complete
one-second snapshot after 250 ms, through the recorded fill and within the
bounded replay window. No snapshot means unavailable. Quotes and simulator
share a data feed and are not independent broker confirmations. After five
complete prior reports with at least 20 receipts, use the median of daily
75th percentile drifts per leg separately for entry and exit, floored at
zero. Score the forecast by 75th percentile pinball loss against zero.
The extra buffer only selects entries. Recorded net already contains costs.
No validation result authorizes policy promotion.
