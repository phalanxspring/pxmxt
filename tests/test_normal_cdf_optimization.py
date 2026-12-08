"""Exact parity with the original standard-normal CDF."""
import numpy as np
import pytest
from scipy.special import ndtr
from scipy.stats import norm
from app.analytics import pricing, probability, expected_value
from tests.test_scanner_limits import make_chain, make_put_quotes, scan


def test_cdf_dense_and_boundary_parity():
    points = np.concatenate((np.linspace(-40, 40, 100001), [-np.inf, np.inf, np.nan]))
    np.testing.assert_array_equal(ndtr(points), norm.cdf(points))
    assert type(ndtr(0.5)) is type(norm.cdf(0.5))


@pytest.mark.parametrize("option_type", ["call", "put"])
@pytest.mark.parametrize("spot", [10., 80., 100., 120., 1000.])
@pytest.mark.parametrize("volatility", [0.01, 0.25, 2.0])
def test_pricing_exact_parity(monkeypatch, option_type, spot, volatility):
    args = (option_type, spot, 100., 30/365, volatility, 0.04, 0.02)
    actual = pricing.black_scholes(*args)
    monkeypatch.setattr(pricing, "ndtr", norm.cdf)
    assert actual == pricing.black_scholes(*args)


@pytest.mark.parametrize("direction", ["above", "below"])
@pytest.mark.parametrize("spot", [10., 100., 1000.])
def test_probability_exact_parity(monkeypatch, direction, spot):
    kwargs = dict(spot=spot, breakeven=100., time_to_expiry=30/365,
                  volatility=0.25, direction=direction, risk_free_rate=0.04,
                  dividend_yield=0.02)
    actual = probability.probability_of_profit(**kwargs)
    monkeypatch.setattr(probability, "ndtr", norm.cdf)
    assert actual == probability.probability_of_profit(**kwargs)


@pytest.mark.parametrize("name", ["expected_call_intrinsic", "expected_put_intrinsic"])
@pytest.mark.parametrize("spot", [10., 100., 1000.])
def test_intrinsic_exact_parity(monkeypatch, name, spot):
    fn = getattr(expected_value, name)
    kwargs = dict(spot=spot, strike=100., time_to_expiry=30/365,
                  volatility=0.25, risk_free_rate=0.04, dividend_yield=0.02)
    actual = fn(**kwargs)
    monkeypatch.setattr(expected_value, "ndtr", norm.cdf)
    assert actual == fn(**kwargs)


def test_scan_exact_parity(monkeypatch):
    chain = make_chain(make_put_quotes(6))
    kwargs = dict(strategies=("bull_put", "bear_put"), return_diagnostics=True,
                  quantity=3, risk_free_rate=0.04, dividend_yield=0.02,
                  commission_per_contract_per_leg=0.65)
    actual = scan(chain, **kwargs)
    assert actual.opportunities
    for module in (pricing, probability, expected_value):
        monkeypatch.setattr(module, "ndtr", norm.cdf)
    assert actual == scan(chain, **kwargs)


@pytest.mark.parametrize(
    "profile",
    ["high_probability_income", "balanced", "maximum_expected_value"],
)
def test_discovery_exact_response_parity(monkeypatch, profile):
    from unittest.mock import Mock

    from benchmarks.benchmark_discovery_service import make_chain, NOW
    from app.analytics.ranking import RankingConfig, RankingProfile
    from app.data.providers.base import MarketDataProvider
    from app.data.services.market_data import MarketDataService
    from app.schemas.opportunities import OpportunityDiscoveryResponse
    from app.services.opportunity_discovery import (
        OpportunityDiscoveryConfig,
        OpportunityDiscoveryService,
    )

    strategies = (
        "bull_put",
        "bear_call",
        "bull_call",
        "bear_put",
    )

    chain = make_chain(1, 6)

    provider = Mock(spec=MarketDataProvider)
    provider.get_option_chain.return_value = chain

    service = OpportunityDiscoveryService(
        MarketDataService(provider)
    )

    config = OpportunityDiscoveryConfig(
        strategies=strategies,
        profile=RankingProfile(profile),
        ranking=RankingConfig(
            research_mode=True,
            minimum_probability_of_profit=0.0,
            maximum_loss=100000.0,
        ),
        quantity=2,
        risk_free_rate=0.04,
        dividend_yield=0.02,
        commission_per_contract_per_leg=0.65,
        limit=100,
    )

    actual = service.discover(
        chain.underlying_symbol,
        config=config,
        now=NOW,
    )

    assert actual.candidate_count == 60
    assert actual.eligible_count == 60
    assert actual.returned_count == 60

    assert {
        item.opportunity.strategy
        for item in actual.opportunities
    } == set(strategies)

    actual_response = (
        OpportunityDiscoveryResponse.model_validate(actual)
    )

    for module in (pricing, probability, expected_value):
        monkeypatch.setattr(module, "ndtr", norm.cdf)

    reference = service.discover(
        chain.underlying_symbol,
        config=config,
        now=NOW,
    )

    reference_response = (
        OpportunityDiscoveryResponse.model_validate(reference)
    )

    assert actual == reference
    assert actual_response == reference_response

    assert (
        actual_response.model_dump_json()
        == reference_response.model_dump_json()
    )

    assert provider.get_option_chain.call_count == 2
