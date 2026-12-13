"""Point-in-time historical chain storage and offline replay."""

from datetime import datetime, timedelta

from app.analytics.replay import Costs, Forecast, replay, summarize, walk_forward
from app.data.options import OptionChain
from app.data.resource_limits import DEFAULT_MAX_OPTION_CONTRACTS
from app.database.repositories.research import record, snapshots
from app.monitoring.time import normalize_utc_timestamp
from app.services.opportunity_input import prepare_opportunity_input


def capture_chain(session, owner, chain: OptionChain, *, available_at: datetime):
    """Index by first availability, never by the earlier market timestamp."""
    available_at = normalize_utc_timestamp(available_at)
    if (len(chain.contracts) > DEFAULT_MAX_OPTION_CONTRACTS
            or chain.as_of > available_at
            or any(x.observed_at > available_at for x in chain.underlying_observations)
            or any(q.quote_timestamp > available_at for q in chain.contracts)):
        raise ValueError("Invalid historical chain chronology or size")
    prepare_opportunity_input(chain, evaluated_at=available_at)
    return record(session, owner, "chain", chain.underlying_symbol, available_at,
                  chain.model_dump(mode="json"))


def chain_at(session, owner, symbol, at):
    row = session.scalar(snapshots(owner, "chain", symbol, at).limit(1))
    if row is None:
        return None
    return OptionChain.model_validate(row.payload)


def backtest(session, owner, symbol, run, forecasts: list[Forecast], costs: Costs,
             *, first_test: datetime, window: timedelta, folds: int, as_of: datetime):
    """Research from supplied forecasts. No data download, optimization or order routing."""
    as_of = normalize_utc_timestamp(as_of)
    first_test = normalize_utc_timestamp(first_test)
    if type(folds) is not int or not 1 <= folds <= 100 or window <= timedelta(0):
        raise ValueError("Invalid holdout window")
    if not 0 < len(forecasts) <= 1000 or any(t.exit > as_of for t in forecasts):
        raise ValueError("Invalid evaluation horizon or budget")
    ids = {(x.entry, x.exit, x.long_symbol, x.short_symbol) for x in forecasts}
    if len(ids) != len(forecasts):
        raise ValueError("Duplicate forecast")
    if first_test + folds * window > as_of:
        raise ValueError("Incomplete holdout window")
    outcomes = []
    for trade in forecasts:
        opening = chain_at(session, owner, symbol, trade.entry)
        closing = chain_at(session, owner, symbol, trade.exit)
        outcomes.append(replay(trade, opening, closing, costs))
    payload = dict(
        version=1, symbol=symbol, costs=costs.model_dump(mode="json"),
        forecast_origin="supplied_offline", universe_verified=False,
        overall=summarize(outcomes), trials=[x.model_dump(mode="json") for x in outcomes],
        windows=walk_forward(outcomes, first_test=first_test, window=window, folds=folds),
    )
    return record(session, owner, "replay", run, as_of, payload)


def publish_context(session, owner, symbol, *, at, bars, benchmark=None,
                    iv_history=(), events=None):
    """Derive a context only from the owner's archived chain available by at."""
    from app.analytics.context import market_context

    chain = chain_at(session, owner, symbol, at)
    if chain is None:
        raise ValueError("No archived chain")
    context = market_context(chain, bars, at=at, benchmark=benchmark,
                             iv_history=iv_history, events=events)
    return record(session, owner, "context", symbol, at, context.model_dump(mode="json"))
