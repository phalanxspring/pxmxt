
from datetime import date, datetime, timedelta, timezone

import pytest

from app.data.market import HistoricalPriceBar, UnderlyingQuote
from app.data.options import OptionChain
from app.data.resource_limits import (
    MarketDataResourceLimitError,
)
from app.data.services.market_data import (
    MarketDataService,
    MarketDataServiceError,
)


NOW = datetime.now(timezone.utc)


def make_quote(symbol="SPY"):
    return UnderlyingQuote(
        symbol=symbol,
        bid=600.00,
        ask=600.10,
        last=600.05,
        quote_timestamp=NOW,
        source="test",
    )


def make_chain(symbol="SPY"):
    return OptionChain(
        underlying_symbol=symbol,
        underlying_price=600.05,
        as_of=NOW,
        contracts=[],
    )


def make_bar(timestamp):
    return HistoricalPriceBar(
        timestamp=timestamp,
        open=100,
        high=105,
        low=99,
        close=103,
        volume=100000,
    )


class FakeMarketDataProvider:
    def __init__(self):
        self.quote = make_quote()
        self.chain = make_chain()
        self.bars = [
            make_bar(NOW),
            make_bar(NOW + timedelta(days=1)),
        ]

        self.quote_error = None
        self.chain_error = None
        self.history_error = None

        self.calls = []

    def get_underlying_quote(self, symbol):
        self.calls.append(("quote", symbol))

        if self.quote_error:
            raise self.quote_error

        return self.quote

    def get_option_chain(
        self,
        symbol,
        *,
        from_date=None,
        to_date=None,
        option_type=None,
        strike_count=None,
    ):
        self.calls.append(
            (
                "chain",
                symbol,
                from_date,
                to_date,
                option_type,
                strike_count,
            )
        )

        if self.chain_error:
            raise self.chain_error

        return self.chain

    def get_historical_prices(
        self,
        symbol,
        *,
        start_date,
        end_date,
    ):
        self.calls.append(
            ("history", symbol, start_date, end_date)
        )

        if self.history_error:
            raise self.history_error

        return self.bars


@pytest.fixture
def provider():
    return FakeMarketDataProvider()


@pytest.fixture
def service(provider):
    return MarketDataService(provider)


def test_service_requires_provider():
    with pytest.raises(ValueError, match="provider is required"):
        MarketDataService(None)


def test_get_underlying_quote_normalizes_symbol(service, provider):
    quote = service.get_underlying_quote(" spy ")

    assert quote.symbol == "SPY"
    assert provider.calls == [("quote", "SPY")]


@pytest.mark.parametrize("symbol", ["", " ", None, 123])
def test_get_underlying_quote_rejects_invalid_symbol(service, symbol):
    with pytest.raises(ValueError, match="Symbol cannot be empty"):
        service.get_underlying_quote(symbol)


def test_get_underlying_quote_rejects_mismatched_symbol(
    service,
    provider,
):
    provider.quote = make_quote("QQQ")

    with pytest.raises(
        MarketDataServiceError,
        match="expected SPY",
    ):
        service.get_underlying_quote("SPY")


def test_get_underlying_quote_rejects_invalid_provider_response(
    service,
    provider,
):
    provider.quote = {"symbol": "SPY"}

    with pytest.raises(
        MarketDataServiceError,
        match="invalid underlying quote",
    ):
        service.get_underlying_quote("SPY")


def test_get_underlying_quote_preserves_provider_exception(
    service,
    provider,
):
    original = RuntimeError("provider unavailable")
    provider.quote_error = original

    with pytest.raises(
        MarketDataServiceError,
        match="Unable to retrieve quote",
    ) as exc_info:
        service.get_underlying_quote("SPY")

    assert exc_info.value.__cause__ is original


def test_get_option_chain_normalizes_symbol_and_forwards_filters(
    service,
    provider,
):
    start = date(2026, 12, 1)
    end = date(2026, 12, 31)

    chain = service.get_option_chain(
        " spy ",
        from_date=start,
        to_date=end,
        option_type="put",
        strike_count=10,
    )

    assert chain.underlying_symbol == "SPY"
    assert provider.calls == [
        ("chain", "SPY", start, end, "put", 10)
    ]


def test_get_option_chain_rejects_mismatched_symbol(
    service,
    provider,
):
    provider.chain = make_chain("QQQ")

    with pytest.raises(
        MarketDataServiceError,
        match="expected SPY",
    ):
        service.get_option_chain("SPY")


def test_get_option_chain_rejects_invalid_provider_response(
    service,
    provider,
):
    provider.chain = {}

    with pytest.raises(
        MarketDataServiceError,
        match="invalid option chain",
    ):
        service.get_option_chain("SPY")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        (
            {
                "from_date": date(2026, 12, 31),
                "to_date": date(2026, 12, 1),
            },
            "from_date cannot be after to_date",
        ),
        (
            {"option_type": "invalid"},
            "option_type must be",
        ),
        (
            {"strike_count": 0},
            "strike_count must be a positive integer",
        ),
        (
            {"strike_count": -1},
            "strike_count must be a positive integer",
        ),
        (
            {"strike_count": True},
            "strike_count must be a positive integer",
        ),
        (
            {"strike_count": 1.5},
            "strike_count must be a positive integer",
        ),
        (
            {"from_date": datetime.now(timezone.utc)},
            "from_date must be a date",
        ),
    ],
)
def test_get_option_chain_rejects_invalid_arguments(
    service,
    kwargs,
    message,
):
    with pytest.raises(ValueError, match=message):
        service.get_option_chain("SPY", **kwargs)


def test_get_option_chain_preserves_provider_exception(
    service,
    provider,
):
    original = RuntimeError("chain unavailable")
    provider.chain_error = original

    with pytest.raises(
        MarketDataServiceError,
        match="Unable to retrieve option chain",
    ) as exc_info:
        service.get_option_chain("SPY")

    assert exc_info.value.__cause__ is original


def test_get_option_chain_propagates_resource_limit_error(
    service,
    provider,
):
    original = MarketDataResourceLimitError(
        "Option chain exceeds contract budget."
    )
    provider.chain_error = original

    with pytest.raises(
        MarketDataResourceLimitError,
        match="Option chain exceeds contract budget",
    ) as exc_info:
        service.get_option_chain("SPY")

    assert exc_info.value is original
    assert provider.calls == [
        ("chain", "SPY", None, None, None, None)
    ]


def test_get_historical_prices_returns_chronological_bars(
    service,
    provider,
):
    bars = service.get_historical_prices(
        " spy ",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
    )

    assert len(bars) == 2
    assert bars[0].timestamp < bars[1].timestamp
    assert provider.calls == [
        (
            "history",
            "SPY",
            date(2026, 12, 1),
            date(2026, 12, 31),
        )
    ]


def test_get_historical_prices_rejects_invalid_date_range(service):
    with pytest.raises(
        ValueError,
        match="start_date cannot be after end_date",
    ):
        service.get_historical_prices(
            "SPY",
            start_date=date(2026, 12, 31),
            end_date=date(2026, 12, 1),
        )


def test_get_historical_prices_rejects_datetime_as_date(service):
    with pytest.raises(
        ValueError,
        match="start_date must be a date",
    ):
        service.get_historical_prices(
            "SPY",
            start_date=datetime.now(timezone.utc),
            end_date=date(2026, 12, 31),
        )


def test_get_historical_prices_rejects_non_list_response(
    service,
    provider,
):
    provider.bars = None

    with pytest.raises(
        MarketDataServiceError,
        match="invalid format",
    ):
        service.get_historical_prices(
            "SPY",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
        )


def test_get_historical_prices_rejects_invalid_bar(
    service,
    provider,
):
    provider.bars = [make_bar(NOW), {"close": 100}]

    with pytest.raises(
        MarketDataServiceError,
        match="invalid historical price bar",
    ):
        service.get_historical_prices(
            "SPY",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
        )


@pytest.mark.parametrize(
    "timestamps",
    [
        [NOW, NOW],
        [NOW + timedelta(days=1), NOW],
    ],
)
def test_get_historical_prices_rejects_duplicate_or_unsorted_bars(
    service,
    provider,
    timestamps,
):
    provider.bars = [make_bar(ts) for ts in timestamps]

    with pytest.raises(
        MarketDataServiceError,
        match="strictly chronological",
    ):
        service.get_historical_prices(
            "SPY",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
        )


def test_get_historical_prices_preserves_provider_exception(
    service,
    provider,
):
    original = RuntimeError("history unavailable")
    provider.history_error = original

    with pytest.raises(
        MarketDataServiceError,
        match="Unable to retrieve historical prices",
    ) as exc_info:
        service.get_historical_prices(
            "SPY",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
        )

    assert exc_info.value.__cause__ is original
