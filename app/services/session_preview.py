"""Display-only session data, isolated from the current discovery factory."""
from datetime import timedelta

from app.data.market_data_quality import MarketDataQualityConfig
from app.market_calendar import MarketCalendar, MarketCalendarError, get_market_session
from app.market_time import exchange_date
from app.services.opportunity_discovery import OpportunityDiscoveryService
from app.services.opportunity_input import prepare_opportunity_input
from app.services.opportunity_quality import OpportunityMarketDataQualityError


def session_window(at):
    day = exchange_date(at)
    previous = upcoming = None
    for offset in range(1, 15):
        session = get_market_session(MarketCalendar.NYSE, day - timedelta(days=offset))
        if session:
            previous = session.market_open
            break
    for offset in range(14):
        session = get_market_session(MarketCalendar.NYSE, day + timedelta(days=offset))
        if not session:
            continue
        if session.market_open <= at < session.market_close:
            return previous, None
        if session.market_close <= at:
            previous = session.market_open
        else:
            upcoming = session.market_open
            break
    if not previous or not upcoming:
        raise MarketCalendarError("Session window unavailable")
    return previous, upcoming


class SessionPreviewService(OpportunityDiscoveryService):
    """One scan, one chain. Never installed as a normal discovery dependency."""

    def __init__(self, service):
        super().__init__(service._market_data, limits=service._limits)
        self.preview = None
        self.older_quotes = []

    def _prepare(self, symbol, config, now):
        snapshot = super()._prepare(symbol, config, now)
        self.review_chain = snapshot[0].chain
        return snapshot

    def _prepare_snapshot(self, chain, evaluated_at, config, quality_config):
        start, upcoming = session_window(evaluated_at)
        current = None
        if upcoming is None:
            try:
                current = super()._prepare_snapshot(chain, evaluated_at, config, quality_config)
                if current[0].eligible_contract_count == len(chain.contracts):
                    return current
            except OpportunityMarketDataQualityError:
                pass
        if not start:
            raise MarketCalendarError("Previous session unavailable")
        # Preserve actual timestamps, valuation time, integrity checks and expiry rules.
        age = (evaluated_at-start).total_seconds()
        prepared = prepare_opportunity_input(
            chain, evaluated_at=evaluated_at, config=MarketDataQualityConfig(age, age, age))
        day = exchange_date(evaluated_at)
        first = max(day+timedelta(days=config.min_dte), exchange_date(upcoming) if upcoming else day)
        last = day+timedelta(days=config.max_dte)
        quotes = []
        for q in prepared.chain.contracts:
            c = q.contract
            if first <= c.expiration <= last and any(s.endswith("_"+c.option_type) for s in config.strategies):
                quotes.append(dict(expiration=c.expiration.isoformat(), contract=c.contract_symbol,
                                   bid=q.bid, ask=q.ask, at=q.quote_timestamp.isoformat()))
        quotes.sort(key=lambda q: (q["expiration"], q["contract"]))
        if current and current[0].eligible_contract_count:
            fresh = {q.contract.contract_symbol for q in current[0].chain.contracts}
            self.older_quotes = [q for q in quotes if q["contract"] not in fresh]
            return current
        self.preview = dict(next_open=upcoming.isoformat() if upcoming else None, quotes=quotes)
        return prepared, evaluated_at, config.min_dte
