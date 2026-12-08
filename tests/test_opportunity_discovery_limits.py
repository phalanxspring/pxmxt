
"""Tests for discovery service resource enforcement."""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from tests.support.market_quality import (
    standard_contract_metadata,
    valid_chain_metadata,
    valid_underlying_observations,
)

from app.analytics.ranking import RankingConfig
from app.data.options import (
    OptionChain,
    OptionContract,
    OptionQuote,
)
from app.data.providers.base import MarketDataProvider
from app.data.services.market_data import MarketDataService
from app.services import opportunity_discovery
from app.services.opportunity_discovery import (
    OpportunityDiscoveryConfig,
    OpportunityDiscoveryService,
)
from app.services.opportunity_limits import (
    OpportunityResourceLimitError,
    OpportunityResourceLimits,
)


NOW = datetime(
    2026, 12, 6, 20, 0,
    tzinfo=timezone.utc,
)


CONFIG = OpportunityDiscoveryConfig(
    strategies=("bull_put",),
    ranking=RankingConfig(
        minimum_probability_of_profit=0.0,
        maximum_loss=10000.0,
    ),
)


def make_chain(
    count,
    *,
    age_seconds=0,
):
    """Create a deterministic synthetic option chain."""

    contracts = []

    for index in range(count):
        contracts.append(
            OptionQuote(
                contract=OptionContract(
                    underlying_symbol="TEST",
                    contract_symbol=f"P{index}",
                    option_type="put",
                    strike=80.0 + index,
                    expiration=(
                        NOW.date()
                        + timedelta(days=30)
                    ),
                    multiplier=100,
                    metadata=standard_contract_metadata("TEST"),
                ),
                bid=1.0 + index * 0.25,
                ask=1.1 + index * 0.25,
                bid_size=20,
                ask_size=20,
                volume=500,
                open_interest=2000,
                implied_volatility=0.25,
                underlying_price=100.0,
                quote_timestamp=(
                    NOW - timedelta(seconds=age_seconds)
                ),
                source="test",
            )
        )

    return OptionChain(
        underlying_symbol="TEST",
        underlying_price=100.0,
        as_of=NOW,
        contracts=contracts,
        metadata=valid_chain_metadata(),
        underlying_observations=(
            valid_underlying_observations(
                "TEST",
                100.0,
                NOW,
            )
        ),
    )


def make_service(chain, *, limits=None):
    """Use a mocked provider with the real discovery pipeline."""

    provider = Mock(spec=MarketDataProvider)

    provider.get_option_chain.return_value = chain

    market_data = MarketDataService(provider)

    if limits is None:
        service = OpportunityDiscoveryService(
            market_data
        )
    else:
        service = OpportunityDiscoveryService(
            market_data,
            limits=limits,
        )

    return service, provider


def discover(service):
    return service.discover(
        "TEST",
        config=CONFIG,
        now=NOW,
    )


def test_discovery_accepts_chain_below_contract_limit():
    service, provider = make_service(
        make_chain(3),
        limits=OpportunityResourceLimits(
            max_contracts=4,
        ),
    )

    result = discover(service)

    assert result.contract_count == 3
    assert result.candidate_count == 3

    provider.get_option_chain.assert_called_once()


def test_discovery_accepts_chain_at_contract_limit():
    service, _ = make_service(
        make_chain(3),
        limits=OpportunityResourceLimits(
            max_contracts=3,
        ),
    )

    result = discover(service)

    assert result.contract_count == 3
    assert result.candidate_count == 3


def test_discovery_rejects_chain_above_contract_limit():
    service, provider = make_service(
        make_chain(4),
        limits=OpportunityResourceLimits(
            max_contracts=3,
        ),
    )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="4 contracts.*limit of 3",
    ):
        discover(service)

    provider.get_option_chain.assert_called_once()


def test_oversized_chain_never_reaches_scanner(
    monkeypatch,
):
    scanner = Mock(
        side_effect=AssertionError(
            "Oversized chains must not reach the scanner."
        )
    )

    monkeypatch.setattr(
        opportunity_discovery,
        "scan_opportunities",
        scanner,
    )

    service, _ = make_service(
        make_chain(4),
        limits=OpportunityResourceLimits(
            max_contracts=3,
        ),
    )

    with pytest.raises(
        OpportunityResourceLimitError
    ):
        discover(service)

    scanner.assert_not_called()


def test_contract_limit_applies_before_liquidity_filtering():
    service, _ = make_service(
        make_chain(
            4,
            age_seconds=60,
        ),
        limits=OpportunityResourceLimits(
            max_contracts=3,
        ),
    )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="4 contracts.*limit of 3",
    ):
        discover(service)


def test_discovery_accepts_workload_below_pair_limit():
    service, _ = make_service(
        make_chain(3),
        limits=OpportunityResourceLimits(
            max_pair_evaluations=4,
        ),
    )

    result = discover(service)

    assert result.candidate_count == 3


def test_discovery_accepts_workload_at_pair_limit():
    service, _ = make_service(
        make_chain(3),
        limits=OpportunityResourceLimits(
            max_pair_evaluations=3,
        ),
    )

    result = discover(service)

    assert result.candidate_count == 3


def test_discovery_rejects_workload_above_pair_limit():
    service, _ = make_service(
        make_chain(3),
        limits=OpportunityResourceLimits(
            max_pair_evaluations=2,
        ),
    )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="3 pairs.*limit of 2",
    ):
        discover(service)


def test_over_budget_workload_never_reaches_candidate_ranking(
    monkeypatch,
):
    original_ranker = (
        opportunity_discovery.rank_opportunities
    )

    ranker = Mock(
        wraps=original_ranker
    )

    monkeypatch.setattr(
        opportunity_discovery,
        "rank_opportunities",
        ranker,
    )

    service, _ = make_service(
        make_chain(3),
        limits=OpportunityResourceLimits(
            max_pair_evaluations=2,
        ),
    )

    with pytest.raises(
        OpportunityResourceLimitError
    ):
        discover(service)

    # The empty-list call validates ranking configuration.
    # Actual candidate ranking must never begin.
    ranker.assert_called_once_with(
        [],
        profile=CONFIG.profile,
        config=CONFIG.ranking,
    )


def test_discovery_enforces_default_contract_limit():
    service, _ = make_service(
        make_chain(1001)
    )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="1001 contracts.*limit of 1000",
    ):
        discover(service)


def test_discovery_enforces_default_pair_limit():
    service, _ = make_service(
        make_chain(142)
    )

    # 142 * 141 / 2 = 10011 potential pairs.
    with pytest.raises(
        OpportunityResourceLimitError,
        match="10011 pairs.*limit of 10000",
    ):
        discover(service)


def test_discovery_result_limit_does_not_bypass_pair_budget():
    service, _ = make_service(
        make_chain(3),
        limits=OpportunityResourceLimits(
            max_pair_evaluations=2,
        ),
    )

    config = OpportunityDiscoveryConfig(
        strategies=("bull_put",),
        ranking=CONFIG.ranking,
        limit=1,
    )

    with pytest.raises(
        OpportunityResourceLimitError
    ):
        service.discover(
            "TEST",
            config=config,
            now=NOW,
        )


def test_discovery_accepts_empty_chain():
    service, _ = make_service(
        make_chain(0),
        limits=OpportunityResourceLimits(
            max_contracts=1,
            max_pair_evaluations=1,
        ),
    )

    result = discover(service)

    assert result.contract_count == 0
    assert result.candidate_count == 0
    assert result.eligible_count == 0
    assert result.returned_count == 0
    assert result.opportunities == ()


def test_filtered_contracts_do_not_consume_pair_budget():
    service, _ = make_service(
        make_chain(
            3,
            age_seconds=60,
        ),
        limits=OpportunityResourceLimits(
            max_contracts=3,
            max_pair_evaluations=1,
        ),
    )

    result = discover(service)

    assert result.contract_count == 3
    assert result.candidate_count == 0
    assert result.returned_count == 0


@pytest.mark.parametrize(
    "limits",
    [
        None,
        {},
        1000,
        "default",
        True,
    ],
)
def test_discovery_rejects_invalid_resource_configuration(
    limits,
):
    provider = Mock(spec=MarketDataProvider)

    market_data = MarketDataService(provider)

    with pytest.raises(
        ValueError,
        match="Invalid opportunity resource limits",
    ):
        OpportunityDiscoveryService(
            market_data,
            limits=limits,
        )

    provider.get_option_chain.assert_not_called()
