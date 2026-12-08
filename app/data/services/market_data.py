
from datetime import date, datetime
from typing import TYPE_CHECKING

from app.data.market import HistoricalPriceBar, UnderlyingQuote
from app.data.options import OptionChain
from app.data.providers.base import OptionType
from app.data.resource_limits import (
    MarketDataResourceLimitError,
)

if TYPE_CHECKING:
    from app.data.providers.base import MarketDataProvider


class MarketDataServiceError(RuntimeError):
    """Raised when a market-data provider fails or returns invalid data."""


class MarketDataService:
    """Provider-neutral service for retrieving normalized market data."""

    def __init__(self, provider: "MarketDataProvider") -> None:
        if provider is None:
            raise ValueError("A market-data provider is required.")

        self._provider = provider

    @staticmethod
    def _validate_symbol(symbol: str) -> str:
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("Symbol cannot be empty.")

        return symbol.strip().upper()

    @staticmethod
    def _validate_date(value: date, field: str) -> None:
        if not isinstance(value, date) or isinstance(value, datetime):
            raise ValueError(f"{field} must be a date.")

    def get_underlying_quote(self, symbol: str) -> UnderlyingQuote:
        """Retrieve and validate the latest underlying quote."""
        symbol = self._validate_symbol(symbol)

        try:
            quote = self._provider.get_underlying_quote(symbol)
        except Exception as exc:
            raise MarketDataServiceError(
                f"Unable to retrieve quote for {symbol}."
            ) from exc

        if not isinstance(quote, UnderlyingQuote):
            raise MarketDataServiceError(
                "Provider returned an invalid underlying quote."
            )

        if quote.symbol != symbol:
            raise MarketDataServiceError(
                f"Provider returned quote for {quote.symbol}, "
                f"expected {symbol}."
            )

        return quote

    def get_option_chain(
        self,
        symbol: str,
        *,
        from_date: date | None = None,
        to_date: date | None = None,
        option_type: OptionType | None = None,
        strike_count: int | None = None,
    ) -> OptionChain:
        """Retrieve and validate an option chain."""
        symbol = self._validate_symbol(symbol)

        if from_date is not None:
            self._validate_date(from_date, "from_date")

        if to_date is not None:
            self._validate_date(to_date, "to_date")

        if (
            from_date is not None
            and to_date is not None
            and from_date > to_date
        ):
            raise ValueError("from_date cannot be after to_date.")

        if option_type not in (None, "call", "put"):
            raise ValueError("option_type must be 'call', 'put', or None.")

        if strike_count is not None:
            if (
                isinstance(strike_count, bool)
                or not isinstance(strike_count, int)
                or strike_count <= 0
            ):
                raise ValueError("strike_count must be a positive integer.")

        try:
            chain = self._provider.get_option_chain(
                symbol,
                from_date=from_date,
                to_date=to_date,
                option_type=option_type,
                strike_count=strike_count,
            )
        except MarketDataResourceLimitError:
            raise
        except Exception as exc:
            raise MarketDataServiceError(
                f"Unable to retrieve option chain for {symbol}."
            ) from exc

        if not isinstance(chain, OptionChain):
            raise MarketDataServiceError(
                "Provider returned an invalid option chain."
            )

        if chain.underlying_symbol != symbol:
            raise MarketDataServiceError(
                f"Provider returned chain for {chain.underlying_symbol}, "
                f"expected {symbol}."
            )

        return chain

    def get_historical_prices(
        self,
        symbol: str,
        *,
        start_date: date,
        end_date: date,
    ) -> list[HistoricalPriceBar]:
        """Retrieve historical bars and enforce chronological ordering."""
        symbol = self._validate_symbol(symbol)

        self._validate_date(start_date, "start_date")
        self._validate_date(end_date, "end_date")

        if start_date > end_date:
            raise ValueError("start_date cannot be after end_date.")

        try:
            bars = self._provider.get_historical_prices(
                symbol,
                start_date=start_date,
                end_date=end_date,
            )
        except Exception as exc:
            raise MarketDataServiceError(
                f"Unable to retrieve historical prices for {symbol}."
            ) from exc

        if not isinstance(bars, list):
            raise MarketDataServiceError(
                "Provider returned historical prices in an invalid format."
            )

        previous_timestamp = None

        for bar in bars:
            if not isinstance(bar, HistoricalPriceBar):
                raise MarketDataServiceError(
                    "Provider returned an invalid historical price bar."
                )

            if (
                previous_timestamp is not None
                and bar.timestamp <= previous_timestamp
            ):
                raise MarketDataServiceError(
                    "Historical bars must be strictly chronological "
                    "with no duplicate timestamps."
                )

            previous_timestamp = bar.timestamp

        return list(bars)
