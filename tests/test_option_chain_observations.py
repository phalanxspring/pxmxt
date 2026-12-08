"""Option-chain underlying observation integration tests."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.data.options import OptionChain
from app.data.underlying_price import (
    UnderlyingPriceBasis,
    UnderlyingPriceObservation,
)
from app.schemas.market_data import OptionChainResponse


NOW = datetime(
    2026, 12, 7, 22, 40,
    tzinfo=timezone.utc,
)


def make_observation(
    *,
    symbol="SPY",
    price=721.96,
    basis=UnderlyingPriceBasis.LAST_TRADE,
    observed_at=NOW,
    is_delayed=False,
):
    return UnderlyingPriceObservation(
        symbol=symbol,
        price=price,
        basis=basis,
        observed_at=observed_at,
        source="test",
        is_delayed=is_delayed,
    )


def make_chain(**overrides):
    values = {
        "underlying_symbol": "SPY",
        "underlying_price": 721.96,
        "as_of": NOW,
        "contracts": [],
    }

    values.update(overrides)

    return OptionChain(**values)


def test_missing_observations_default_to_empty():
    chain = make_chain()

    assert chain.underlying_observations == ()


def test_single_observation_preserved():
    observation = make_observation()

    chain = make_chain(
        underlying_observations=(observation,),
    )

    assert chain.underlying_observations == (
        observation,
    )


def test_multiple_observations_preserved():
    midpoint = make_observation(
        price=721.915,
        basis=UnderlyingPriceBasis.BID_ASK_MIDPOINT,
    )

    last = make_observation()

    chain = make_chain(
        underlying_observations=(midpoint, last),
    )

    assert chain.underlying_observations == (
        midpoint,
        last,
    )


def test_reference_price_remains_independent():
    observation = make_observation(price=720.0)

    chain = make_chain(
        underlying_price=721.96,
        underlying_observations=(observation,),
    )

    assert chain.underlying_price == 721.96

    assert (
        chain.underlying_observations[0].price
        == 720.0
    )


@pytest.mark.parametrize(
    "symbol",
    ["spy", " SPY ", "SpY"],
)
def test_normalized_symbol_matches(symbol):
    observation = make_observation(symbol=symbol)

    chain = make_chain(
        underlying_observations=(observation,),
    )

    assert chain.underlying_observations[0].symbol == "SPY"


@pytest.mark.parametrize(
    "symbol",
    ["QQQ", "AAPL", "MSFT"],
)
def test_mismatched_symbol_rejected(symbol):
    observation = make_observation(symbol=symbol)

    with pytest.raises(
        ValidationError,
        match="must belong to the chain underlying",
    ):
        make_chain(
            underlying_observations=(observation,),
        )


def test_mixed_symbols_rejected():
    valid = make_observation()
    invalid = make_observation(symbol="QQQ")

    with pytest.raises(ValidationError):
        make_chain(
            underlying_observations=(valid, invalid),
        )


@pytest.mark.parametrize(
    "offset",
    [-86400, -30, 0, 30, 86400],
)
def test_observation_timestamp_preserved(offset):
    observed_at = NOW + timedelta(seconds=offset)

    observation = make_observation(
        observed_at=observed_at,
    )

    chain = make_chain(
        underlying_observations=(observation,),
    )

    assert (
        chain.underlying_observations[0].observed_at
        == observed_at
    )

    assert chain.as_of == NOW


@pytest.mark.parametrize(
    "is_delayed",
    [True, False, None],
)
def test_delay_status_preserved(is_delayed):
    observation = make_observation(
        is_delayed=is_delayed,
    )

    chain = make_chain(
        underlying_observations=(observation,),
    )

    assert (
        chain.underlying_observations[0].is_delayed
        is is_delayed
    )


def test_observation_collection_is_tuple():
    observation = make_observation()

    chain = make_chain(
        underlying_observations=[observation],
    )

    assert isinstance(
        chain.underlying_observations,
        tuple,
    )


def test_observation_collection_is_frozen():
    chain = make_chain()

    with pytest.raises(ValidationError):
        chain.underlying_observations = ()


def test_invalid_observation_rejected():
    with pytest.raises(ValidationError):
        make_chain(
            underlying_observations=({"price": 100},),
        )


def test_domain_json_round_trip():
    chain = make_chain(
        underlying_observations=(make_observation(),),
    )

    restored = OptionChain.model_validate_json(
        chain.model_dump_json()
    )

    assert restored == chain


def test_response_preserves_observations():
    chain = make_chain(
        underlying_observations=(make_observation(),),
    )

    response = OptionChainResponse.model_validate(
        chain.model_dump()
    )

    assert (
        response.underlying_observations
        == chain.underlying_observations
    )


def test_response_preserves_empty_observations():
    chain = make_chain()

    response = OptionChainResponse.model_validate(
        chain.model_dump()
    )

    assert response.underlying_observations == ()


def test_response_json_round_trip():
    chain = make_chain(
        underlying_observations=(make_observation(),),
    )

    response = OptionChainResponse.model_validate(
        chain.model_dump()
    )

    restored = OptionChainResponse.model_validate_json(
        response.model_dump_json()
    )

    assert restored == response


def test_response_serialization_fields():
    chain = make_chain(
        underlying_observations=(make_observation(),),
    )

    response = OptionChainResponse.model_validate(
        chain.model_dump()
    )

    serialized = response.model_dump(mode="json")

    observation = serialized[
        "underlying_observations"
    ][0]

    assert observation["symbol"] == "SPY"
    assert observation["price"] == 721.96
    assert observation["basis"] == "last_trade"
    assert observation["source"] == "test"
    assert observation["is_delayed"] is False

    assert "observed_at" in observation
