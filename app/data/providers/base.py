from datetime import date
from typing import Literal, Protocol, runtime_checkable

from app.data.market import HistoricalPriceBar, UnderlyingQuote
from app.data.options import OptionChain


OptionType = Literal["call", "put"]


@runtime_checkable
class MarketDataProvider(Protocol):
    """Provider-neutral interface for market data retrieval."""

    def get_underlying_quote(
        self,
        symbol: str,
    ) -> UnderlyingQuote:
        """Retrieve the latest underlying quote."""
        ...

    def get_option_chain(
        self,
        symbol: str,
        *,
        from_date: date | None = None,
        to_date: date | None = None,
        option_type: OptionType | None = None,
        strike_count: int | None = None,
    ) -> OptionChain:
        """Retrieve and normalize an option chain."""
        ...

    def get_historical_prices(
        self,
        symbol: str,
        *,
        start_date: date,
        end_date: date,
    ) -> list[HistoricalPriceBar]:
        """Retrieve historical underlying OHLCV bars."""
        ...
