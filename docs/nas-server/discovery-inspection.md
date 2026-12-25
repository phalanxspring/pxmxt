# Discovery calculation inspection

Select a current ranking row, then **Calculations & Qwen**. The dialog pins the scan. Close and reopen to see a newer scan. A pending model result may populate the dialog only for the matching snapshot. Session reset closes it.

- The scan rank identifies the candidate in the backend response. The component calculation is displayed for scored verticals. Chart fit is a separate management-style calculation. A veto overrides the comparison. POP and expected P/L are backend model outputs.
- Qwen returns a preferred rank, comparison rank, focus and optional notes, context emphasis and support. Support is an ordinal assessment. It is not a win probability. The UI labels differences computed from scan metrics and does not infer a pairwise model verdict for other rows.
- A paired dashboard requesting details can inspect the structured model input when a validated Qwen response arrives. Signed leg references point to the contract list, with positive for long and negative for short. The first element of a leg group is its zero-based expiry index. Headline strings are displayed as text. No manual tokens, order identifiers or session credentials are included in the model payload. No new persistent review store or model calls.
- Previous-scan comparisons match strategy, expiry and contracts. They expire with the scanning session. Archived chart points do not recreate this dialog.

## /NQ credit spread replay

Run `.venv/bin/python -m app.analytics.nq_scalp < observations.jsonl` from the project root in an isolated research environment. This standalone paper experiment has no broker adapter, order route or effect on the dashboard ledger. Each input contains one preselected, same-expiry, one-lot vertical. The caller must verify the underlying, contract identities, rights, expiry, market session and point units before constructing a file.

First line example

    {"future":"/NQH27","expiry":1800000000,"right":"put","short":20000,"long":19990}

Each subsequent line contains a strictly increasing Unix timestamp in seconds and three synchronized books. Supply timer observations during gaps. Missing books cannot supply prices.

    {"now":1790000000,"future":{"at":1790000000,"bid":20010,"ask":20010.25,"bid_size":2,"ask_size":1,"realtime":true},"short":{"at":1790000000,"bid":8,"ask":8.5,"bid_size":1,"ask_size":1,"realtime":true},"long":{"at":1790000000,"bid":2.5,"ask":3,"bid_size":1,"ask_size":2,"realtime":true}}

The baseline crosses both books immediately. The delayed scenario requires updated quotes at least 250 ms after the signal. These are synthetic timing assumptions. Both require displayed size and reject delayed or older-than-one-second quotes. Leg timestamp skew is limited to 250 ms. Neither scenario models queue priority, partial fills, exchange routing or complex-order liquidity.

Entry uses three successive favorable underlying midpoints, an out-of-the-money short strike and opening credit above the one-point round-trip allowance. Credit equals short bid minus long ask. Closing debit equals short ask minus long bid. The net result in points deducts the one-point allowance in addition to crossing both books. This allowance is a test input, not a broker fee quote.

Take the first net gain or recovery to flat. A 30% credit capture is tracked as a target. Exit on adverse midpoint reversal, a ten-point adverse underlying move or a feed gap. At 60 seconds, continue underwater only if the executable debit has improved over the last three to five seconds, has not just worsened and its observed improvement rate could cover the deficit by 180 seconds. Recheck every observation. This heuristic is unvalidated and may fail. At 180 seconds trigger an unconditional exit. Triggers latch until valid prices arrive. A deadline cannot guarantee a fill. Never infer a profit from a trigger label. Check net_points and unresolved outcomes.
