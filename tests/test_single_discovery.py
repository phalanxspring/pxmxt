from datetime import datetime, timezone, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.analytics.standalone import evaluate_leg
from app.data.filters import filter_chain_by_expiration
from tests.test_opportunity_api import api_client
from tests.test_discovery_intraday import intraday_chain, freeze

PATH = "/api/v1/opportunities/standalone/SPY"
AT = datetime(2026, 12, 11, 15, tzinfo=timezone.utc)
OPTIONS = dict(min_dte=0, max_dte=0, research_mode=True,
               minimum_probability_of_profit=0, maximum_loss=50000)
SINGLES = ("long_call", "long_put", "short_call", "short_put")
SPREADS = ("bull_call", "bear_call", "bull_put", "bear_put")


def test_auth_required():
    with TestClient(app) as client:
        assert client.get(PATH).status_code == 401


@pytest.mark.parametrize("strategy", SINGLES + SPREADS)
@pytest.mark.parametrize("days", [*range(8), 30])
def test_all_strategies_at_short_and_long_durations(api_client, monkeypatch, days, strategy):
    client, provider = api_client
    at = AT - timedelta(days=days)
    freeze(monkeypatch, at)
    monkeypatch.setenv("ALLOW_SHORT_OPTION_RESEARCH", "true")
    provider.get_option_chain.return_value = intraday_chain(at, days)
    path = PATH if strategy in SINGLES else "/api/v1/opportunities/SPY"
    result = client.get(path, params=dict(OPTIONS, strategies=strategy, min_dte=days, max_dte=days))
    assert result.status_code == 200, result.text
    body = result.json()
    if strategy == "short_call":
        assert body["eligible_count"] == 0
        assert body["rejected"] == {"unbounded_loss": 3}
        assert all(item["maximum_loss"] is None for item in body["excluded_unbounded_research"])
        assert len(body["excluded_unbounded_research"]) == 3
    elif strategy in SINGLES:
        assert len(body["opportunities"]) == 3
        assert {item["strategy"] for item in body["opportunities"]} == {strategy}
        probabilities = [item["net_probability_of_profit"] for item in body["opportunities"]]
        assert probabilities == sorted(probabilities, reverse=True)
    else:
        assert body["opportunities"]
        assert body["opportunities"][0]["opportunity"]["strategy"] == strategy


def test_short_guard_and_research_risk_limits(api_client, monkeypatch):
    client, provider = api_client
    monkeypatch.delenv("ALLOW_SHORT_OPTION_RESEARCH", raising=False)
    freeze(monkeypatch, AT)
    provider.get_option_chain.return_value = intraday_chain(AT)
    for strategy in SINGLES[2:]:
        assert client.get(PATH, params=dict(OPTIONS, strategies=strategy)).status_code == 403
    provider.get_option_chain.assert_not_called()
    for override in [dict(maximum_loss=1), dict(minimum_volume=501),
                     dict(minimum_remaining_seconds=21601), dict(quantity=21)]:
        result = client.get(PATH, params={**OPTIONS, **override})
        assert result.status_code == 200
        assert result.json()["opportunities"] == []


@pytest.mark.parametrize("side", SINGLES)
def test_net_payoff_at_breakeven_and_scaling(side):
    items = filter_chain_by_expiration(intraday_chain(AT), now=AT, min_dte=0).eligible
    timed = next(i for i in items if side.endswith(i.quote.contract.option_type))
    leg = evaluate_leg(timed, side, spot=100, quantity=2, commission=.65, rate=0, dividend=0)
    assert leg.commission_cost == 1.3
    direction = -1 if side.startswith("short") else 1
    assert leg.entry_price == (timed.quote.ask if direction == 1 else timed.quote.bid)
    intrinsic = abs(leg.breakeven - leg.strike)
    assert direction * (intrinsic - leg.entry_price) * 200 - 1.3 == pytest.approx(0)
    assert 0 <= leg.net_probability_of_profit <= 1
    if leg.maximum_loss is not None:
        assert leg.expected_net_pnl >= -leg.maximum_loss
    if leg.maximum_profit is not None:
        assert leg.expected_net_pnl <= leg.maximum_profit


def test_nonfinite_iv_and_missing_size_rejected(api_client, monkeypatch):
    client, provider = api_client
    freeze(monkeypatch, AT)
    chain = intraday_chain(AT)
    provider.get_option_chain.return_value = chain.model_copy(update={
        "contracts": [q.model_copy(update=(
            {"ask_size": 0} if q.contract.option_type == "put"
            else {"implied_volatility": float("nan")}
        )) for q in chain.contracts]
    })
    response = client.get(PATH, params=OPTIONS)
    assert response.status_code == 200
    assert response.json()["opportunities"] == []


def test_short_call_never_eligible_outside_research(api_client, monkeypatch):
    client, provider = api_client
    freeze(monkeypatch, AT)
    monkeypatch.setenv("ALLOW_SHORT_OPTION_RESEARCH", "true")
    provider.get_option_chain.return_value = intraday_chain(AT)
    response = client.get(PATH, params=dict(OPTIONS, research_mode=False, strategies="short_call"))
    assert response.status_code == 200
    assert response.json()["opportunities"] == []
    assert response.json()["excluded_unbounded_research"] == []
