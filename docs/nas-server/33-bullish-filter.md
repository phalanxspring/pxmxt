# Weak-market bullish spread study

The isolated shadow worker writes bullish-filter-YYYY-MM-DD.json and a bullish_filter
timestamp in status.json during regular sessions and the closing flush. The filter
uses QQQ spot from each original entered signal. Skip bull_call and bull_put
only when that price is strictly below 99.5% of the previous NYSE session close.
The archived close must have been received before today's open. Missing inputs
are excluded and flagged. NDX is outside scope. No new quotes or model calls.

Each portfolio retains its own observed net after costs. Skip effects equal
avoided losses less forgone gains. Skipping every matched trade leaves zero
net and an undefined win rate. Open or unresolved trades supply no realized
result. No replacement trades, changes to capacity or subsequent risk decisions
are simulated. The study observes simulated fills, not unfilled signals.

Run .venv/bin/python -m review.bullish_shadow ROOT YYYY-MM-DD after close with
the local research archive as ROOT. December 30 and 31, 2026 are exploratory.
Duplicate managed policies on December 30 are not independent samples.
Forward evidence starts January 4, 2027. No automatic promotion.
