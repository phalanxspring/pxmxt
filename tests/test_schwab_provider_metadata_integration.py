"""Integration tests for Schwab option-chain metadata."""

from copy import deepcopy
from datetime import date, datetime, timezone
from unittest.mock import Mock

import pytest

from app.data.resource_limits import (
    MarketDataResourceLimitError,
)

from app.data.chain_metadata import OptionChainMetadata
from app.data.contract_metadata import (
    DeliverableAssetType,
    ExerciseStyle,
    OptionContractMetadata,
    SettlementType,
)
from app.data.providers import (
    SchwabDataError,
    SchwabMarketDataProvider,
)
from app.data.services.market_data import MarketDataService
from app.schemas.market_data import OptionChainResponse


EXPIRATION = date(2027, 1, 8)
EXPIRATION_KEY = "2027-01-08:32"

OPTION_TIMESTAMP = 1796678100004
UNDERLYING_TIMESTAMP = 1796681449049

OPTION_TIME = datetime.fromtimestamp(
    OPTION_TIMESTAMP / 1000,
    tz=timezone.utc,
)

UNDERLYING_TIME = datetime.fromtimestamp(
    UNDERLYING_TIMESTAMP / 1000,
    tz=timezone.utc,
)


def make_contract(option_type="CALL", **overrides):
    right = "C" if option_type == "CALL" else "P"

    entry = {
        "symbol": f"SPY   270108{right}00719000",
        "putCall": option_type,
        "strikePrice": 719.0,
        "expirationDate": (
            "2027-01-08T21:00:00.000+00:00"
        ),
        "multiplier": 100.0,
        "bid": 17.52,
        "ask": 17.67,
        "last": 17.51,
        "bidSize": 136,
        "askSize": 133,
        "totalVolume": 1200,
        "openInterest": 2500,
        "volatility": 17.699,
        "quoteTimeInLong": OPTION_TIMESTAMP,
        "nonStandard": False,
        "mini": False,
        "exerciseType": "A",
        "settlementType": "P",
        "optionRoot": "SPY",
        "optionDeliverablesList": [
            {
                "symbol": "SPY",
                "assetType": "STOCK",
                "deliverableUnits": 100.0,
                "currencyType": None,
            },
        ],
    }

    entry.update(overrides)

    return entry


def make_payload():
    return {
        "symbol": "SPY",
        "status": "SUCCESS",
        "underlyingPrice": 720.83,
        "isDelayed": False,
        "isChainTruncated": False,
        "numberOfContracts": 2,
        "underlying": {
            "symbol": "SPY",
            "quoteTime": UNDERLYING_TIMESTAMP,
            "delayed": False,
            "bid": 720.73,
            "ask": 720.85,
            "last": 720.83,
        },
        "callExpDateMap": {
            EXPIRATION_KEY: {
                "719.0": [make_contract("CALL")],
            },
        },
        "putExpDateMap": {
            EXPIRATION_KEY: {
                "719.0": [make_contract("PUT")],
            },
        },
    }


def call_entry(payload):
    return payload["callExpDateMap"][
        EXPIRATION_KEY
    ]["719.0"][0]


def put_entry(payload):
    return payload["putExpDateMap"][
        EXPIRATION_KEY
    ]["719.0"][0]


def make_provider(payload, **kwargs):
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = payload

    client = Mock()
    client.get_option_chain.return_value = response

    provider = SchwabMarketDataProvider(
        client,
        **kwargs,
    )

    return provider, client


def retrieve_chain(payload, **kwargs):
    provider, _ = make_provider(payload)

    return provider.get_option_chain(
        "SPY",
        **kwargs,
    )


# ============================================================
# Complete provider normalization
# ============================================================


def test_complete_chain_metadata():
    chain = retrieve_chain(make_payload())

    assert chain.underlying_symbol == "SPY"
    assert chain.underlying_price == 720.83
    assert len(chain.contracts) == 2

    assert chain.metadata.is_delayed is False
    assert chain.metadata.is_truncated is False
    assert chain.metadata.underlying_is_delayed is False

    assert (
        chain.metadata.underlying_quote_timestamp
        == UNDERLYING_TIME
    )


def test_standard_contract_metadata():
    chain = retrieve_chain(make_payload())

    for quote in chain.contracts:
        contract = quote.contract
        metadata = contract.metadata

        assert contract.multiplier == 100
        assert contract.expiration == EXPIRATION
        assert contract.strike == 719.0

        assert metadata.non_standard is False
        assert metadata.mini is False

        assert (
            metadata.exercise_style
            == ExerciseStyle.AMERICAN
        )

        assert (
            metadata.settlement_type
            == SettlementType.PHYSICAL
        )

        assert metadata.option_root == "SPY"
        assert len(metadata.deliverables) == 1

        deliverable = metadata.deliverables[0]

        assert deliverable.symbol == "SPY"

        assert (
            deliverable.asset_type
            == DeliverableAssetType.EQUITY
        )

        assert deliverable.units == 100.0
        assert deliverable.currency is None


def test_calls_and_puts_normalized_independently():
    payload = make_payload()

    put_entry(payload)["nonStandard"] = True
    put_entry(payload)["optionRoot"] = "SPY1"
    put_entry(payload)["symbol"] = "SPY1  270108P00719000"

    chain = retrieve_chain(payload)

    quotes = {
        quote.contract.option_type: quote
        for quote in chain.contracts
    }

    assert quotes["call"].contract.metadata.non_standard is False
    assert quotes["put"].contract.metadata.non_standard is True

    assert quotes["call"].contract.metadata.option_root == "SPY"
    assert quotes["put"].contract.metadata.option_root == "SPY1"


def test_quote_timestamps_remain_independent():
    before = datetime.now(timezone.utc)

    chain = retrieve_chain(make_payload())

    after = datetime.now(timezone.utc)

    assert before <= chain.as_of <= after

    assert (
        chain.metadata.underlying_quote_timestamp
        == UNDERLYING_TIME
    )

    for quote in chain.contracts:
        assert quote.quote_timestamp == OPTION_TIME

    assert OPTION_TIME != UNDERLYING_TIME


def test_existing_quote_economics_preserved():
    chain = retrieve_chain(make_payload())

    quote = chain.contracts[0]

    assert quote.bid == 17.52
    assert quote.ask == 17.67
    assert quote.last == 17.51
    assert quote.volume == 1200
    assert quote.open_interest == 2500
    assert quote.bid_size == 136
    assert quote.ask_size == 133
    assert quote.source == "schwab"

    assert quote.implied_volatility == pytest.approx(
        0.17699
    )


# ============================================================
# Adjusted and unsupported contracts
# ============================================================


def test_adjusted_deliverables_preserved():
    payload = make_payload()
    entry = call_entry(payload)

    entry["nonStandard"] = True
    entry["optionRoot"] = "SPY1"
    entry["symbol"] = "SPY1  270108C00719000"

    entry["optionDeliverablesList"].append(
        {
            "symbol": "USD",
            "assetType": "CASH",
            "deliverableUnits": 25.0,
            "currencyType": "USD",
        }
    )

    chain = retrieve_chain(payload)

    metadata = chain.contracts[0].contract.metadata

    assert metadata.non_standard is True
    assert metadata.option_root == "SPY1"
    assert len(metadata.deliverables) == 2

    assert (
        metadata.deliverables[1].asset_type
        == DeliverableAssetType.CASH
    )

    assert metadata.deliverables[1].units == 25.0


def test_mini_contract_multiplier_preserved():
    payload = make_payload()
    entry = call_entry(payload)

    entry["mini"] = True
    entry["multiplier"] = 10.0

    entry["optionDeliverablesList"][0][
        "deliverableUnits"
    ] = 10.0

    chain = retrieve_chain(payload)

    contract = chain.contracts[0].contract

    assert contract.multiplier == 10
    assert contract.metadata.mini is True

    assert (
        contract.metadata.deliverables[0].units
        == 10.0
    )


def test_european_cash_settlement_preserved():
    payload = make_payload()

    call_entry(payload).update(
        {
            "exerciseType": "E",
            "settlementType": "C",
        }
    )

    chain = retrieve_chain(payload)

    metadata = chain.contracts[0].contract.metadata

    assert metadata.exercise_style == ExerciseStyle.EUROPEAN
    assert metadata.settlement_type == SettlementType.CASH


def test_missing_contract_metadata_remains_unknown():
    payload = make_payload()

    entry = call_entry(payload)

    for field in (
        "nonStandard",
        "mini",
        "exerciseType",
        "settlementType",
        "optionRoot",
        "optionDeliverablesList",
    ):
        entry.pop(field)

    chain = retrieve_chain(payload)

    assert (
        chain.contracts[0].contract.metadata
        == OptionContractMetadata()
    )


def test_malformed_deliverable_remains_unknown():
    payload = make_payload()

    call_entry(payload)[
        "optionDeliverablesList"
    ].append(None)

    chain = retrieve_chain(payload)

    assert (
        chain.contracts[0].contract.metadata.deliverables
        is None
    )


# ============================================================
# Multiplier validation
# ============================================================


@pytest.mark.parametrize(
    "value, expected",
    [
        (100, 100),
        (100.0, 100),
        (10, 10),
        (150, 150),
    ],
)
def test_explicit_multiplier_preserved(value, expected):
    payload = make_payload()

    call_entry(payload)["multiplier"] = value

    chain = retrieve_chain(payload)

    assert (
        chain.contracts[0].contract.multiplier
        == expected
    )


def test_missing_multiplier_rejected():
    payload = make_payload()

    call_entry(payload).pop("multiplier")

    with pytest.raises(
        SchwabDataError,
        match="multiplier",
    ):
        retrieve_chain(payload)


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        False,
        0,
        -1,
        0.5,
        100.5,
        float("nan"),
        float("inf"),
        float("-inf"),
        "invalid",
    ],
)
def test_invalid_multiplier_rejected(value):
    payload = make_payload()

    call_entry(payload)["multiplier"] = value

    with pytest.raises(
        SchwabDataError,
        match="multiplier",
    ):
        retrieve_chain(payload)


# ============================================================
# Strike consistency
# ============================================================


@pytest.mark.parametrize(
    "strike_key",
    [
        "719",
        "719.00",
        "719.000",
    ],
)
def test_equivalent_strike_map_keys_accepted(strike_key):
    payload = make_payload()

    strikes = payload["callExpDateMap"][
        EXPIRATION_KEY
    ]

    strikes[strike_key] = strikes.pop("719.0")

    chain = retrieve_chain(payload)

    assert chain.contracts[0].contract.strike == 719.0


@pytest.mark.parametrize(
    "strike_key",
    [
        "",
        "invalid",
        "0",
        "-719",
        "nan",
        "inf",
        719,
        None,
    ],
)
def test_invalid_strike_map_key_rejected(strike_key):
    payload = make_payload()

    strikes = payload["callExpDateMap"][
        EXPIRATION_KEY
    ]

    strikes[strike_key] = strikes.pop("719.0")

    with pytest.raises(SchwabDataError):
        retrieve_chain(payload)


@pytest.mark.parametrize(
    "strike",
    [718.0, 720.0, 719.5],
)
def test_mismatched_contract_strike_rejected(strike):
    payload = make_payload()

    call_entry(payload)["strikePrice"] = strike

    with pytest.raises(
        SchwabDataError,
        match="strike does not match",
    ):
        retrieve_chain(payload)


# ============================================================
# Option type and expiration consistency
# ============================================================


@pytest.mark.parametrize(
    "value",
    ["CALL", "call", " Call "],
)
def test_matching_option_type_accepted(value):
    payload = make_payload()

    call_entry(payload)["putCall"] = value

    chain = retrieve_chain(payload)

    assert (
        chain.contracts[0].contract.option_type
        == "call"
    )


@pytest.mark.parametrize(
    "value",
    ["PUT", "UNKNOWN", "", 100, True, [], {}],
)
def test_contradictory_option_type_rejected(value):
    payload = make_payload()

    call_entry(payload)["putCall"] = value

    with pytest.raises(
        SchwabDataError,
        match="Option type",
    ):
        retrieve_chain(payload)


def test_missing_option_type_uses_map():
    payload = make_payload()

    call_entry(payload).pop("putCall")

    chain = retrieve_chain(payload)

    assert (
        chain.contracts[0].contract.option_type
        == "call"
    )


def test_null_option_type_uses_map():
    payload = make_payload()

    call_entry(payload)["putCall"] = None

    chain = retrieve_chain(payload)

    assert (
        chain.contracts[0].contract.option_type
        == "call"
    )


def test_put_type_mismatch_rejected():
    payload = make_payload()

    put_entry(payload)["putCall"] = "CALL"

    with pytest.raises(
        SchwabDataError,
        match="Option type",
    ):
        retrieve_chain(payload)


def test_expiration_mismatch_rejected():
    payload = make_payload()

    call_entry(payload)["expirationDate"] = (
        "2027-01-15T21:00:00+00:00"
    )

    with pytest.raises(
        SchwabDataError,
        match="expiration does not match",
    ):
        retrieve_chain(payload)


# ============================================================
# Chain quality metadata
# ============================================================


def test_delayed_chain_preserved():
    payload = make_payload()

    payload["isDelayed"] = True

    chain = retrieve_chain(payload)

    assert chain.metadata.is_delayed is True


def test_truncated_chain_preserved():
    payload = make_payload()

    payload["isChainTruncated"] = True

    chain = retrieve_chain(payload)

    assert chain.metadata.is_truncated is True


def test_delayed_underlying_preserved():
    payload = make_payload()

    payload["underlying"]["delayed"] = True

    chain = retrieve_chain(payload)

    assert chain.metadata.underlying_is_delayed is True


def test_missing_chain_metadata_remains_unknown():
    payload = make_payload()

    payload.pop("isDelayed")
    payload.pop("isChainTruncated")
    payload.pop("underlying")

    chain = retrieve_chain(payload)

    assert chain.metadata == OptionChainMetadata()


def test_malformed_chain_metadata_remains_unknown():
    payload = make_payload()

    payload["isDelayed"] = "false"
    payload["isChainTruncated"] = 0

    payload["underlying"]["delayed"] = "false"
    payload["underlying"]["quoteTime"] = True

    chain = retrieve_chain(payload)

    assert chain.metadata == OptionChainMetadata()


def test_missing_underlying_delay_not_inferred():
    payload = make_payload()

    payload["underlying"].pop("delayed")

    chain = retrieve_chain(payload)

    assert chain.metadata.is_delayed is False
    assert chain.metadata.underlying_is_delayed is None


def test_underlying_trade_time_not_used_as_quote_time():
    payload = make_payload()

    payload["underlying"].pop("quoteTime")

    payload["underlying"]["tradeTime"] = (
        UNDERLYING_TIMESTAMP
    )

    chain = retrieve_chain(payload)

    assert chain.metadata.underlying_quote_timestamp is None


# ============================================================
# Provider request and resource boundaries
# ============================================================


@pytest.mark.parametrize(
    "option_type, expected_type",
    [
        ("call", "CALL"),
        ("put", "PUT"),
    ],
)
def test_option_type_filter_preserves_metadata(
    option_type,
    expected_type,
):
    provider, client = make_provider(make_payload())

    chain = provider.get_option_chain(
        "spy",
        option_type=option_type,
        strike_count=5,
    )

    assert len(chain.contracts) == 1

    assert (
        chain.contracts[0].contract.option_type
        == option_type
    )

    assert (
        chain.contracts[0].contract.metadata.non_standard
        is False
    )

    assert chain.metadata.is_delayed is False

    client.get_option_chain.assert_called_once_with(
        "SPY",
        contract_type=expected_type,
        strike_count=5,
        include_underlying_quote=True,
        strategy="SINGLE",
        from_date=None,
        to_date=None,
    )


def test_contract_limit_preserved():
    provider, _ = make_provider(
        make_payload(),
        max_contracts=1,
    )

    with pytest.raises(
        MarketDataResourceLimitError,
        match="normalization limit",
    ):
        provider.get_option_chain("SPY")


def test_exact_contract_limit_accepted():
    provider, _ = make_provider(
        make_payload(),
        max_contracts=2,
    )

    chain = provider.get_option_chain("SPY")

    assert len(chain.contracts) == 2
    assert chain.metadata.is_delayed is False


def test_payload_not_modified():
    payload = make_payload()
    original = deepcopy(payload)

    retrieve_chain(payload)

    assert payload == original


# ============================================================
# Service and API schema integration
# ============================================================


def test_market_data_service_preserves_metadata():
    provider, _ = make_provider(make_payload())

    service = MarketDataService(provider)

    chain = service.get_option_chain("spy")

    assert chain.metadata.is_delayed is False

    assert (
        chain.metadata.underlying_quote_timestamp
        == UNDERLYING_TIME
    )

    assert (
        chain.contracts[0].contract.metadata.non_standard
        is False
    )


def test_api_schema_preserves_provider_metadata():
    chain = retrieve_chain(make_payload())

    response = OptionChainResponse.model_validate(
        chain.model_dump(),
    )

    assert response.metadata == chain.metadata

    assert len(response.contracts) == 2

    for actual, expected in zip(
        response.contracts,
        chain.contracts,
        strict=True,
    ):
        assert (
            actual.contract.metadata
            == expected.contract.metadata
        )


def test_complete_provider_response_json_round_trip():
    chain = retrieve_chain(make_payload())

    response = OptionChainResponse.model_validate(
        chain.model_dump(),
    )

    restored = OptionChainResponse.model_validate_json(
        response.model_dump_json(),
    )

    assert restored == response
# ============================================================
# Underlying price observation integration
# ============================================================


OBSERVATION_TRADE_TIME = 1796683181620
OBSERVATION_BID_TIME = 1796683132834
OBSERVATION_ASK_TIME = 1796683133834


def make_observation_payload():
    payload = make_payload()

    payload["underlying"].update({
        "tradeTime": OBSERVATION_TRADE_TIME,
    })

    return payload


def make_complete_observation_payload():
    payload = make_observation_payload()

    payload["underlying"].update({
        "bidTime": OBSERVATION_BID_TIME,
        "askTime": OBSERVATION_ASK_TIME,
    })

    return payload


def observation_timestamp(milliseconds):
    return datetime.fromtimestamp(
        milliseconds / 1000,
        tz=timezone.utc,
    )


def test_provider_preserves_last_trade_observation():
    payload = make_observation_payload()

    chain = retrieve_chain(payload)

    assert len(chain.underlying_observations) == 1

    observation = chain.underlying_observations[0]

    assert observation.symbol == "SPY"
    assert observation.price == 720.83
    assert observation.basis.value == "last_trade"
    assert observation.source == "schwab"
    assert observation.is_delayed is False

    assert observation.observed_at == (
        observation_timestamp(
            OBSERVATION_TRADE_TIME
        )
    )


def test_provider_preserves_both_observations():
    chain = retrieve_chain(
        make_complete_observation_payload()
    )

    assert len(chain.underlying_observations) == 2

    midpoint, last = chain.underlying_observations

    assert midpoint.basis.value == "bid_ask_midpoint"
    assert midpoint.price == pytest.approx(720.79)

    assert midpoint.observed_at == (
        observation_timestamp(
            OBSERVATION_BID_TIME
        )
    )

    assert last.basis.value == "last_trade"
    assert last.price == 720.83

    assert last.observed_at == (
        observation_timestamp(
            OBSERVATION_TRADE_TIME
        )
    )


def test_provider_does_not_infer_observation_timestamp():
    chain = retrieve_chain(make_payload())

    assert chain.underlying_observations == ()

    assert (
        chain.metadata.underlying_quote_timestamp
        == UNDERLYING_TIME
    )


def test_provider_preserves_reference_price_independently():
    payload = make_observation_payload()

    payload["underlyingPrice"] = 725.0

    chain = retrieve_chain(payload)

    assert chain.underlying_price == 725.0

    assert (
        chain.underlying_observations[0].price
        == 720.83
    )


def test_provider_preserves_option_quote_timestamp():
    chain = retrieve_chain(
        make_observation_payload()
    )

    observation = chain.underlying_observations[0]

    for quote in chain.contracts:
        assert quote.quote_timestamp == OPTION_TIME

        assert (
            quote.quote_timestamp
            != observation.observed_at
        )


def test_provider_preserves_chain_quote_timestamp():
    chain = retrieve_chain(
        make_observation_payload()
    )

    assert (
        chain.metadata.underlying_quote_timestamp
        == UNDERLYING_TIME
    )

    assert (
        chain.underlying_observations[0].observed_at
        != UNDERLYING_TIME
    )


@pytest.mark.parametrize(
    "value",
    [True, False, None],
)
def test_provider_preserves_observation_delay_status(
    value,
):
    payload = make_complete_observation_payload()

    payload["underlying"]["delayed"] = value

    chain = retrieve_chain(payload)

    assert len(chain.underlying_observations) == 2

    for observation in chain.underlying_observations:
        assert observation.is_delayed is value

    assert chain.metadata.underlying_is_delayed is value


def test_provider_does_not_infer_underlying_delay_status():
    payload = make_observation_payload()

    del payload["underlying"]["delayed"]

    chain = retrieve_chain(payload)

    assert chain.metadata.is_delayed is False

    assert (
        chain.underlying_observations[0].is_delayed
        is None
    )


@pytest.mark.parametrize(
    "field",
    ["bidTime", "askTime"],
)
def test_provider_requires_both_midpoint_timestamps(
    field,
):
    payload = make_complete_observation_payload()

    del payload["underlying"][field]

    chain = retrieve_chain(payload)

    assert len(chain.underlying_observations) == 1

    assert (
        chain.underlying_observations[0].basis.value
        == "last_trade"
    )


def test_provider_preserves_midpoint_without_last_trade():
    payload = make_complete_observation_payload()

    del payload["underlying"]["tradeTime"]

    chain = retrieve_chain(payload)

    assert len(chain.underlying_observations) == 1

    assert (
        chain.underlying_observations[0].basis.value
        == "bid_ask_midpoint"
    )


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        0,
        -1,
        "1796683181620",
        float("nan"),
        float("inf"),
    ],
)
def test_provider_rejects_invalid_trade_timestamp(
    value,
):
    payload = make_observation_payload()

    payload["underlying"]["tradeTime"] = value

    chain = retrieve_chain(payload)

    assert chain.underlying_observations == ()

    assert len(chain.contracts) == 2


def test_provider_does_not_modify_observation_payload():
    payload = make_complete_observation_payload()

    original = deepcopy(payload)

    retrieve_chain(payload)

    assert payload == original


def test_market_data_service_preserves_observations():
    payload = make_complete_observation_payload()

    provider, client = make_provider(payload)

    service = MarketDataService(provider)

    chain = service.get_option_chain("spy")

    assert chain.underlying_symbol == "SPY"

    assert len(chain.underlying_observations) == 2

    assert (
        chain.underlying_observations[0].price
        == pytest.approx(720.79)
    )

    assert (
        chain.underlying_observations[1].price
        == 720.83
    )

    client.get_option_chain.assert_called_once()


def test_provider_observations_survive_response_schema():
    chain = retrieve_chain(
        make_complete_observation_payload()
    )

    response = OptionChainResponse.model_validate(
        chain.model_dump()
    )

    assert (
        response.underlying_observations
        == chain.underlying_observations
    )

    assert response.metadata == chain.metadata


def test_provider_observations_survive_json_round_trip():
    chain = retrieve_chain(
        make_complete_observation_payload()
    )

    response = OptionChainResponse.model_validate(
        chain.model_dump()
    )

    restored = OptionChainResponse.model_validate_json(
        response.model_dump_json()
    )

    assert restored == response


def test_complete_provider_service_serialization_path():
    provider, client = make_provider(
        make_complete_observation_payload()
    )

    service = MarketDataService(provider)

    chain = service.get_option_chain("SPY")

    response = OptionChainResponse.model_validate(
        chain.model_dump()
    )

    serialized = response.model_dump(mode="json")

    observations = serialized[
        "underlying_observations"
    ]

    assert len(observations) == 2

    midpoint, last = observations

    assert midpoint["symbol"] == "SPY"
    assert midpoint["basis"] == "bid_ask_midpoint"
    assert midpoint["price"] == pytest.approx(720.79)
    assert midpoint["source"] == "schwab"
    assert midpoint["is_delayed"] is False

    assert last["symbol"] == "SPY"
    assert last["basis"] == "last_trade"
    assert last["price"] == 720.83
    assert last["source"] == "schwab"
    assert last["is_delayed"] is False

    assert (
        midpoint["observed_at"]
        != last["observed_at"]
    )

    assert serialized["underlying_price"] == 720.83

    assert serialized["metadata"]["is_delayed"] is False

    assert (
        serialized["metadata"]["is_truncated"]
        is False
    )

    assert len(serialized["contracts"]) == 2

    client.get_option_chain.assert_called_once()
