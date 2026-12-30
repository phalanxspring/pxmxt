# L.2001–2200 · Profit retention research, first increment

The isolated worker attempts a private profit-YYYY-MM-DD.json once a minute from December 31, 2026 during the existing NYSE session and closing flush. Check status.json profit_study timestamp and errors before relying on a snapshot. Invalid or absent ledgers prevent publication. The four ledgers stay independent. Operational includes QQQ and NDX. The other arms cover QQQ. No additional subscriptions, inference, order routing, paper rule or dashboard changes.

## Experiments

* L.2001–2040. Replay realized net receipts in integer cents, aggregating simultaneous closes. Compare unrestricted entries with stops at $50, $100, $150, $250, $350 and $500, plus a target of one first-fill modeled risk unit. Peak starts at zero. Giveback is peak less final realized net. A lock excludes subsequent fills until next session. Same-time fills and positions already open remain exposed through their original exits. Reconstruct from receipts on each update, including after restart.
* L.2041–2060. At realized peaks of $100, $200, $300 and $400, stop at or below $50, $140, $240 and $340 respectively. Stop at $500 regardless of pullback.
* L.2061–2080. Exploratory continuation proxy after reaching $100. Compare later entries with skipping them using up to 60 earlier forward reports. At least 20 settled sessions reaching $100 required. Stop if mean additional net minus two standard errors is nonpositive. Until qualified, use only the $500 ceiling. This is a conservative heuristic, not an optimal policy or a formal confidence guarantee.
* L.2081–2100. At each close use the current five-minute slot's preceding QQQ information. Target $100 for reversal above 40%, otherwise $250 for elevated volatility, $350 for quiet range, $500 for quiet directional. Missing frames leave entries unrestricted and count as missing. Apply QQQ as market context to the whole operational ledger.
* L.2101–2140. Compare with the actual paper path including its existing safeguards. Delta is withheld with any unfinished baseline trade. Sessions without any fills have zero realized net. No substitute fills, capital recycling, cancellation latency or feedback into signals is simulated. Limits on new entries cannot guarantee a minimum final profit.
* L.2141–2160. Structured aggregate evidence for later model review. No Qwen prompts, training or scoring changes in this increment.
* L.2161–2180. Run `.venv/bin/python -m review.profit_view ~/.local/share/pxmxt-shadow/results` to create a private static profit-retention.html in the results directory. Select session and arm. Regenerate to refresh. Hosted controls remain out of scope.
* L.2181–2200. Historical reports are excluded from forward comparison. The review flag needs 20 earlier settled sessions where entries changed with no missing frames and mean improvement above two standard errors. It is a screening statistic conditional on affected days. Correlation, policy selection bias, multiple comparisons and strategy drift require separate validation. Never auto-promote.

## Verification

Use isolated pytest storage and tests/test_profit_shadow.py plus tests/test_shadow_engine.py. Validate the first forward session independently against receipt close times, target crossings, retained exits, missing frames and controller timestamps. Prior days are descriptive only. Keep generated reports outside Git.
