"""Integration tests for opportunity discovery."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from tests.support.market_quality import (
    standard_contract_metadata,
    valid_chain_metadata,
    valid_underlying_observations,
)

from app.analytics.ranking import (
    RankingConfig,
    RankingProfile,
)
from app.data.options import (
    OptionChain,
    OptionContract,
    OptionQuote,
)
from app.data.providers.base import MarketDataProvider
from app.data.services.market_data import (
    MarketDataService,
    MarketDataServiceError,
)
from app.services.opportunity_discovery import (
    OpportunityDiscoveryConfig,
    OpportunityDiscoveryService,
)


NOW = datetime(
    2026, 12, 7, 20, 0,
    tzinfo=timezone.utc,
)

EXPIRATION = NOW.date() + timedelta(days=30)


@pytest.fixture
def option_chain():
    contracts = [
        ("P90", "put", 90, 1.00, 1.10),
        ("P95", "put", 95, 1.50, 1.60),
        ("P100", "put", 100, 2.50, 2.60),
        ("C100", "call", 100, 2.50, 2.60),
        ("C105", "call", 105, 1.50, 1.60),
        ("C110", "call", 110, 1.00, 1.10),
    ]

    quotes = []

    for symbol, option_type, strike, bid, ask in contracts:
        contract = OptionContract(
            underlying_symbol="SPY",
            contract_symbol=symbol,
            option_type=option_type,
            strike=strike,
            expiration=EXPIRATION,
            multiplier=100,
            metadata=standard_contract_metadata("SPY"),
        )

        quotes.append(
            OptionQuote(
                contract=contract,
                bid=bid,
                ask=ask,
                bid_size=20,
                ask_size=20,
                volume=500,
                open_interest=2000,
                implied_volatility=0.25,
                underlying_price=100.0,
                quote_timestamp=NOW,
                source="test",
            )
        )

    return OptionChain(
        underlying_symbol="SPY",
        underlying_price=100.0,
        as_of=NOW,
        contracts=quotes,
        metadata=valid_chain_metadata(),
        underlying_observations=(
            valid_underlying_observations(
                "SPY",
                100.0,
                NOW,
            )
        ),
    )


@pytest.fixture
def discovery(option_chain):
    provider = Mock(spec=MarketDataProvider)

    provider.get_option_chain.return_value = (
        option_chain
    )

    market_data = MarketDataService(provider)

    service = OpportunityDiscoveryService(
        market_data
    )

    return service, provider


@pytest.fixture
def permissive_config():
    return OpportunityDiscoveryConfig(
        ranking=RankingConfig(
            research_mode=True,
            minimum_probability_of_profit=0.0,
            maximum_loss=10000.0,
        ),
    )


def test_default_discovery_returns_credit_spreads(
    discovery,
):
    service, provider = discovery

    chain = provider.get_option_chain.return_value
    provider.get_option_chain.return_value = chain.model_copy(update={
        "contracts": [
            quote.model_copy(update={"bid": 3.0, "ask": 3.1})
            if quote.contract.contract_symbol == "P95" else quote
            for quote in chain.contracts
        ],
    })

    result = service.discover(
        " spy ",
        now=NOW,
    )

    assert result.symbol == "SPY"
    assert result.underlying_price == 100.0
    assert result.chain_as_of == NOW
    assert result.evaluated_at == NOW

    assert result.profile == (
        RankingProfile.HIGH_PROBABILITY_INCOME
    )

    assert result.contract_count == 6
    assert result.applied_policy.research_mode is False
    assert result.opportunities

    assert all(
        item.opportunity.strategy
        in ("bull_put", "bear_call")
        for item in result.opportunities
    )

    assert all(
        item.opportunity.net_probability_of_profit >= 0.60
        and item.opportunity.expected_net_pnl > 0
        for item in result.opportunities
    )

    assert all(
        item.opportunity.economics.net_max_loss <= 500.0
        for item in result.opportunities
    )

    provider.get_option_chain.assert_called_once_with(
        "SPY",
        from_date=NOW.date() + timedelta(days=7),
        to_date=NOW.date() + timedelta(days=60),
        option_type=None,
        strike_count=None,
    )


def test_discovery_supports_all_four_strategies(
    discovery,
    permissive_config,
):
    service, _ = discovery

    config = replace(
        permissive_config,
        strategies=(
            "bull_put",
            "bear_call",
            "bull_call",
            "bear_put",
        ),
    )

    result = service.discover(
        "SPY",
        config=config,
        now=NOW,
    )

    strategies = {
        item.opportunity.strategy
        for item in result.opportunities
    }

    assert strategies == {
        "bull_put",
        "bear_call",
        "bull_call",
        "bear_put",
    }


@pytest.mark.parametrize(
    ("strategies", "option_type"),
    [
        (("bull_put",), "put"),
        (("bear_put",), "put"),
        (("bear_call",), "call"),
        (("bull_call",), "call"),
        (("bull_put", "bear_put"), "put"),
        (("bull_call", "bear_call"), "call"),
        (("bull_put", "bear_call"), None),
    ],
)
def test_discovery_requests_correct_option_type(
    discovery,
    permissive_config,
    strategies,
    option_type,
):
    service, provider = discovery

    config = replace(
        permissive_config,
        strategies=strategies,
        strike_count=20,
        min_dte=10,
        max_dte=45,
    )

    service.discover(
        "SPY",
        config=config,
        now=NOW,
    )

    provider.get_option_chain.assert_called_once_with(
        "SPY",
        from_date=NOW.date() + timedelta(days=10),
        to_date=NOW.date() + timedelta(days=45),
        option_type=option_type,
        strike_count=20,
    )


def test_discovery_returns_ranked_results(
    discovery,
    permissive_config,
):
    service, _ = discovery

    result = service.discover(
        "SPY",
        config=permissive_config,
        now=NOW,
    )

    assert result.opportunities

    scores = [
        item.score
        for item in result.opportunities
    ]

    assert scores == sorted(
        scores,
        reverse=True,
    )

    assert all(
        0.0 <= score <= 100.0
        for score in scores
    )

    assert (
        result.candidate_count
        >= result.eligible_count
        >= result.returned_count
    )


def test_discovery_limit_preserves_total_counts(
    discovery,
    permissive_config,
):
    service, _ = discovery

    complete = service.discover(
        "SPY",
        config=permissive_config,
        now=NOW,
    )

    limited = service.discover(
        "SPY",
        config=replace(
            permissive_config,
            limit=1,
        ),
        now=NOW,
    )

    assert complete.returned_count > 1

    assert limited.returned_count == 1

    assert limited.candidate_count == (
        complete.candidate_count
    )

    assert limited.eligible_count == (
        complete.eligible_count
    )

    assert limited.opportunities == (
        complete.opportunities[:1]
    )


@pytest.mark.parametrize(
    "profile",
    list(RankingProfile),
)
def test_discovery_supports_ranking_profiles(
    discovery,
    permissive_config,
    profile,
):
    service, _ = discovery

    result = service.discover(
        "SPY",
        config=replace(
            permissive_config,
            profile=profile,
        ),
        now=NOW,
    )

    assert result.profile == profile
    assert result.opportunities

    assert all(
        item.profile == profile
        for item in result.opportunities
    )


def test_discovery_handles_empty_chain(
    discovery,
    option_chain,
):
    service, provider = discovery

    provider.get_option_chain.return_value = (
        option_chain.model_copy(
            update={"contracts": []},
        )
    )

    result = service.discover(
        "SPY",
        now=NOW,
    )

    assert result.contract_count == 0
    assert result.candidate_count == 0
    assert result.eligible_count == 0
    assert result.returned_count == 0
    assert result.opportunities == ()


def test_discovery_rejects_stale_quotes(
    discovery,
    option_chain,
):
    service, provider = discovery

    stale_quotes = [
        quote.model_copy(
            update={
                "quote_timestamp": (
                    NOW - timedelta(seconds=31)
                ),
            },
        )
        for quote in option_chain.contracts
    ]

    provider.get_option_chain.return_value = (
        option_chain.model_copy(
            update={"contracts": stale_quotes},
        )
    )

    result = service.discover(
        "SPY",
        now=NOW,
    )

    assert result.contract_count == 6
    assert result.candidate_count == 0
    assert result.opportunities == ()


def test_discovery_rejects_future_quotes(
    discovery,
    option_chain,
):
    service, provider = discovery

    future_quotes = [
        quote.model_copy(
            update={
                "quote_timestamp": (
                    NOW + timedelta(seconds=1)
                ),
            },
        )
        for quote in option_chain.contracts
    ]

    provider.get_option_chain.return_value = (
        option_chain.model_copy(
            update={"contracts": future_quotes},
        )
    )

    result = service.discover(
        "SPY",
        now=NOW,
    )

    assert result.candidate_count == 0
    assert result.opportunities == ()


@pytest.mark.parametrize(
    "field",
    ["volume", "open_interest"],
)
def test_discovery_rejects_unknown_liquidity(
    discovery,
    option_chain,
    field,
):
    service, provider = discovery

    quotes = [
        quote.model_copy(
            update={field: None},
        )
        for quote in option_chain.contracts
    ]

    provider.get_option_chain.return_value = (
        option_chain.model_copy(
            update={"contracts": quotes},
        )
    )

    result = service.discover(
        "SPY",
        now=NOW,
    )

    assert result.candidate_count == 0
    assert result.opportunities == ()


def test_discovery_enforces_maximum_loss(
    discovery,
    permissive_config,
):
    service, _ = discovery

    config = replace(
        permissive_config,
        ranking=replace(
            permissive_config.ranking,
            maximum_loss=1.0,
        ),
    )

    result = service.discover(
        "SPY",
        config=config,
        now=NOW,
    )

    assert result.candidate_count > 0
    assert result.eligible_count == 0
    assert result.opportunities == ()


def test_discovery_propagates_provider_failure(
    discovery,
):
    service, provider = discovery

    provider.get_option_chain.side_effect = (
        RuntimeError("Provider unavailable")
    )

    with pytest.raises(MarketDataServiceError):
        service.discover(
            "SPY",
            now=NOW,
        )


def test_discovery_rejects_mismatched_symbol(
    discovery,
):
    service, _ = discovery

    with pytest.raises(MarketDataServiceError):
        service.discover(
            "OTHER",
            now=NOW,
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"strategies": ()},
        {"strategies": ("invalid",)},
        {"strategies": ("bull_put", "bull_put")},
        {"profile": "invalid"},
        {"quantity": 0},
        {"quantity": True},
        {"min_dte": -1},
        {"max_dte": 0},
        {"min_dte": 60, "max_dte": 7},
        {"limit": 0},
        {"limit": True},
        {"strike_count": 0},
        {"strike_count": True},
        {"risk_free_rate": float("nan")},
        {"dividend_yield": float("inf")},
        {"commission_per_contract_per_leg": -1.0},
        {"max_quote_age_seconds": -1.0},
        {"max_quote_age_seconds": float("inf")},
        {
            "ranking": RankingConfig(
                minimum_probability_of_profit=1.1,
            ),
        },
        {
            "ranking": RankingConfig(
                maximum_loss=0.0,
            ),
        },
    ],
)
def test_invalid_configuration_rejected_before_fetch(
    discovery,
    overrides,
):
    service, provider = discovery

    config = replace(
        OpportunityDiscoveryConfig(),
        **overrides,
    )

    with pytest.raises(ValueError):
        service.discover(
            "SPY",
            config=config,
            now=NOW,
        )

    provider.get_option_chain.assert_not_called()


def test_naive_time_rejected_before_fetch(
    discovery,
):
    service, provider = discovery

    with pytest.raises(ValueError):
        service.discover(
            "SPY",
            now=NOW.replace(tzinfo=None),
        )

    provider.get_option_chain.assert_not_called()


def test_discovery_requires_market_data_service():
    with pytest.raises(ValueError):
        OpportunityDiscoveryService(None)


@pytest.mark.parametrize("days", [7, 60])
def test_discovery_exchange_date_range(discovery, option_chain, permissive_config, days):
    service, provider = discovery
    now = datetime(2026, 12, 8, 1, tzinfo=timezone.utc)
    expiration = date(2026, 12, 7) + timedelta(days=days)
    quotes = [q.model_copy(update={
        "quote_timestamp": now,
        "contract": q.contract.model_copy(update={"expiration": expiration}),
    }) for q in option_chain.contracts]
    provider.get_option_chain.return_value = option_chain.model_copy(update={
        "as_of": now, "contracts": quotes,
        "underlying_observations": valid_underlying_observations("SPY", 100.0, now),
    })
    config = replace(permissive_config, min_dte=days, max_dte=days)
    result = service.discover("SPY", config=config, now=now)
    provider.get_option_chain.assert_called_once_with(
        "SPY", from_date=expiration, to_date=expiration,
        option_type=None, strike_count=None,
    )
    assert result.candidate_count > 0
    assert result.opportunities


def test_discovery_rejects_exchange_midnight_crossing(discovery, permissive_config, monkeypatch):
    from app.services import opportunity_discovery as module
    service, provider = discovery
    before = datetime(2026, 12, 8, 4, 59, 58, tzinfo=timezone.utc)
    after = before + timedelta(seconds=4)
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return next(instants)
    instants = iter((before, after))
    monkeypatch.setattr(module, "datetime", Clock)
    with pytest.raises(MarketDataServiceError, match="Exchange date changed"):
        service.discover("SPY", config=permissive_config)
    assert provider.get_option_chain.call_count == 1


@pytest.mark.parametrize("value", [-1, float("inf"), float("nan"), True, False, "1", None])
def test_invalid_minimum_remaining_time_before_fetch(discovery, value):
    service, provider = discovery
    with pytest.raises(ValueError, match="minimum remaining seconds"):
        service.discover("SPY", config=replace(OpportunityDiscoveryConfig(),
                         minimum_remaining_seconds=value), now=NOW)
    provider.get_option_chain.assert_not_called()


def test_discovery_expiration_threshold(discovery, permissive_config):
    from app.expiration_time import resolve_expiration_timing

    service, provider = discovery
    chain = provider.get_option_chain.return_value
    remaining = resolve_expiration_timing(chain.contracts[0].contract,
                                         evaluated_at=NOW).remaining_seconds
    baseline = service.discover("SPY", config=permissive_config, now=NOW)
    boundary = service.discover("SPY", config=replace(permissive_config,
                                minimum_remaining_seconds=remaining), now=NOW)
    rejected = service.discover("SPY", config=replace(permissive_config,
                                minimum_remaining_seconds=remaining + 1), now=NOW)
    assert baseline == boundary
    assert baseline.candidate_count == 6
    assert rejected.candidate_count == rejected.eligible_count == rejected.returned_count == 0
    assert rejected.quality == baseline.quality
    diagnostics = rejected.scan_diagnostics
    assert diagnostics.filtered_contract_count == diagnostics.potential_pair_count == 0
    assert diagnostics.rejected_pair_count == 0
    counts = diagnostics.expiration_rejection_counts
    assert counts.insufficient_remaining_time_count == 6
    assert counts.invalid_expiration_count == counts.unsupported_contract_count == counts.expired_count == 0


def test_discovery_calendar_failure_propagates(discovery, permissive_config, monkeypatch):
    from app import expiration_time
    from app.market_calendar import MarketCalendarError

    def fail(*args, **kwargs):
        raise MarketCalendarError("calendar unavailable")

    monkeypatch.setattr(expiration_time, "get_market_session", fail)
    service, _ = discovery
    with pytest.raises(MarketCalendarError, match="calendar unavailable"):
        service.discover("SPY", config=permissive_config, now=NOW)
