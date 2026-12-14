"""API regression tests for mandatory market-data quality."""

from datetime import datetime, timedelta, timezone
from tests.support.expiration_fixtures import fixture_expiration
from unittest.mock import Mock, patch

import pytest

from fastapi.testclient import TestClient

from app.api.auth import get_current_user
from app.api.dependencies import (
    get_opportunity_discovery_factory,
)
from app.data.chain_metadata import OptionChainMetadata
from app.data.options import OptionChain
from app.data.providers.base import MarketDataProvider
from app.data.services.market_data import MarketDataService
from app.main import app
from app.services.opportunity_discovery import (
    OpportunityDiscoveryService,
)
from tests.support.market_quality import (
    valid_underlying_observations,
)


ENDPOINT = "/api/v1/opportunities/SPY"

ERROR_CODE = "market_data_quality_rejected"

ERROR_MESSAGE = (
    "Market data does not meet "
    "discovery quality requirements."
)

SCANNER_PATH = (
    "app.services.opportunity_discovery.scan_opportunities"
)


def make_chain(
    *,
    delayed=False,
    truncated=False,
    underlying_delayed=False,
    chain_age=0,
    observation_age=0,
    observation_delayed=False,
    missing_observation=False,
    reference_price=100.0,
    verified_price=100.0,
):
    now = datetime.now(timezone.utc)

    observations = valid_underlying_observations(
        "SPY",
        verified_price,
        now - timedelta(seconds=observation_age),
    )

    observations = tuple(
        observation.model_copy(
            update={"is_delayed": observation_delayed}
        )
        for observation in observations
    )

    return OptionChain(
        underlying_symbol="SPY",
        underlying_price=reference_price,
        as_of=now - timedelta(seconds=chain_age),
        contracts=[],
        metadata=OptionChainMetadata(
            is_delayed=delayed,
            is_truncated=truncated,
            underlying_is_delayed=underlying_delayed,
        ),
        underlying_observations=(
            ()
            if missing_observation
            else observations
        ),
    )


@pytest.fixture
def quality_api():
    provider = Mock(spec=MarketDataProvider)

    service = OpportunityDiscoveryService(
        MarketDataService(provider)
    )

    factory = Mock(return_value=service)

    original_overrides = (
        app.dependency_overrides.copy()
    )

    try:
        app.dependency_overrides[get_current_user] = (
            lambda: {"sub": "quality-regression-test"}
        )

        app.dependency_overrides[
            get_opportunity_discovery_factory
        ] = lambda: factory

        with TestClient(app) as client:
            yield client, provider, factory

    finally:
        app.dependency_overrides.clear()

        app.dependency_overrides.update(
            original_overrides
        )


def request_chain(quality_api, chain, **kwargs):
    client, provider, _ = quality_api

    provider.get_option_chain.return_value = chain

    return client.get(ENDPOINT, **kwargs)


def assert_quality_error(response):
    assert response.status_code == 503

    assert "retry-after" not in response.headers

    assert response.headers["content-type"].startswith(
        "application/json"
    )

    payload = response.json()

    assert set(payload) == {"detail"}

    detail = payload["detail"]

    assert set(detail) == {
        "code",
        "message",
        "symbol",
        "reasons",
        "observation_reasons",
    }

    assert detail["code"] == ERROR_CODE
    assert detail["message"] == ERROR_MESSAGE
    assert detail["symbol"] == "SPY"

    assert isinstance(detail["reasons"], list)
    assert isinstance(
        detail["observation_reasons"],
        list,
    )

    assert detail["reasons"]

    assert all(
        isinstance(reason, str)
        for reason in detail["reasons"]
    )

    assert all(
        isinstance(reason, str)
        for reason in detail["observation_reasons"]
    )

    return detail


# ============================================================
# Successful responses
# ============================================================


def test_valid_empty_chain_returns_success(quality_api):
    response = request_chain(
        quality_api,
        make_chain(),
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["symbol"] == "SPY"
    assert payload["contract_count"] == 0
    assert payload["candidate_count"] == 0
    assert payload["eligible_count"] == 0
    assert payload["returned_count"] == 0
    assert payload["opportunities"] == []


def test_verified_price_exposed_in_response(quality_api):
    response = request_chain(
        quality_api,
        make_chain(
            reference_price=125.0,
            verified_price=100.0,
        ),
    )

    assert response.status_code == 200

    assert response.json()["underlying_price"] == 100.0


# ============================================================
# Chain quality rejection
# ============================================================


@pytest.mark.parametrize(
    "arguments,expected_reason",
    [
        (
            {"delayed": True},
            "chain_delayed",
        ),
        (
            {"delayed": None},
            "chain_delay_unknown",
        ),
        (
            {"truncated": True},
            "chain_truncated",
        ),
        (
            {"truncated": None},
            "chain_truncation_unknown",
        ),
        (
            {"underlying_delayed": True},
            "underlying_delayed",
        ),
        (
            {"underlying_delayed": None},
            "underlying_delay_unknown",
        ),
        (
            {"chain_age": 60},
            "chain_stale",
        ),
        (
            {"chain_age": -60},
            "chain_timestamp_future",
        ),
        (
            {"missing_observation": True},
            "underlying_observations_missing",
        ),
    ],
)
def test_chain_quality_rejection(
    quality_api,
    arguments,
    expected_reason,
):
    response = request_chain(
        quality_api,
        make_chain(**arguments),
    )

    detail = assert_quality_error(response)

    assert expected_reason in detail["reasons"]


@pytest.mark.parametrize(
    "arguments,expected_reason",
    [
        (
            {"observation_age": 60},
            "underlying_observation_stale",
        ),
        (
            {"observation_age": -60},
            "underlying_observation_future",
        ),
        (
            {"observation_delayed": True},
            "underlying_observation_delayed",
        ),
        (
            {"observation_delayed": None},
            "underlying_observation_delay_unknown",
        ),
    ],
)
def test_underlying_observation_diagnostics(
    quality_api,
    arguments,
    expected_reason,
):
    response = request_chain(
        quality_api,
        make_chain(**arguments),
    )

    detail = assert_quality_error(response)

    assert (
        "no_eligible_underlying_observation"
        in detail["reasons"]
    )

    assert (
        expected_reason
        in detail["observation_reasons"]
    )


def test_multiple_chain_reasons_preserved(quality_api):
    response = request_chain(
        quality_api,
        make_chain(
            delayed=True,
            truncated=True,
            underlying_delayed=True,
        ),
    )

    detail = assert_quality_error(response)

    assert {
        "chain_delayed",
        "chain_truncated",
        "underlying_delayed",
    }.issubset(detail["reasons"])


def test_observation_reasons_sorted_and_unique(
    quality_api,
):
    chain = make_chain(
        observation_age=60,
        observation_delayed=True,
    )

    observations = chain.underlying_observations

    chain = chain.model_copy(
        update={
            "underlying_observations": (
                observations + observations
            ),
        }
    )

    response = request_chain(
        quality_api,
        chain,
    )

    detail = assert_quality_error(response)

    reasons = detail["observation_reasons"]

    assert reasons == sorted(set(reasons))

    assert "underlying_observation_stale" in reasons

    assert "underlying_observation_delayed" in reasons


def test_missing_observation_has_empty_diagnostics(
    quality_api,
):
    response = request_chain(
        quality_api,
        make_chain(missing_observation=True),
    )

    detail = assert_quality_error(response)

    assert detail["observation_reasons"] == []


def test_quality_failure_never_reaches_scanner(
    quality_api,
):
    with patch(SCANNER_PATH) as scanner:
        response = request_chain(
            quality_api,
            make_chain(delayed=True),
        )

        assert_quality_error(response)

        scanner.assert_not_called()


# ============================================================
# Request parameters cannot weaken quality
# ============================================================


@pytest.mark.parametrize(
    "requested_age",
    [0, 5, 15, 30],
)
def test_quote_age_cannot_relax_underlying_quality(
    quality_api,
    requested_age,
):
    response = request_chain(
        quality_api,
        make_chain(observation_age=60),
        params={
            "max_quote_age_seconds": requested_age,
        },
    )

    detail = assert_quality_error(response)

    assert (
        "underlying_observation_stale"
        in detail["observation_reasons"]
    )


# ============================================================
# Resource and provider behavior
# ============================================================


def test_capacity_released_after_quality_failure(
    quality_api,
):
    response = request_chain(
        quality_api,
        make_chain(delayed=True),
    )

    assert_quality_error(response)

    response = request_chain(
        quality_api,
        make_chain(),
    )

    assert response.status_code == 200


def test_repeated_quality_failures_release_capacity(
    quality_api,
):
    for _ in range(5):
        response = request_chain(
            quality_api,
            make_chain(truncated=True),
        )

        assert_quality_error(response)

    response = request_chain(
        quality_api,
        make_chain(),
    )

    assert response.status_code == 200


def test_provider_failure_remains_bad_gateway(
    quality_api,
):
    client, provider, _ = quality_api

    provider.get_option_chain.side_effect = (
        RuntimeError("Synthetic provider failure")
    )

    response = client.get(ENDPOINT)

    assert response.status_code == 502

    assert response.json() == {
        "detail": (
            "Unable to retrieve opportunity market data."
        ),
    }


def test_provider_exception_details_not_exposed(
    quality_api,
):
    client, provider, _ = quality_api

    provider.get_option_chain.side_effect = (
        RuntimeError("PRIVATE_TEST_PROVIDER_DETAILS")
    )

    response = client.get(ENDPOINT)

    assert response.status_code == 502

    assert (
        "PRIVATE_TEST_PROVIDER_DETAILS"
        not in response.text
    )


# ============================================================
# Authentication and request validation
# ============================================================


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer malformed-token"},
    ],
)
def test_authentication_precedes_quality_evaluation(
    quality_api,
    headers,
    monkeypatch,
):
    monkeypatch.setenv("AUTHENTIK_ISSUER", "https://auth.invalid")
    monkeypatch.setenv("AUTHENTIK_AUDIENCE", "test")
    monkeypatch.setenv("AUTHENTIK_JWKS_URL", "https://auth.invalid/jwks")
    client, provider, factory = quality_api

    provider.get_option_chain.return_value = (
        make_chain(delayed=True)
    )

    del app.dependency_overrides[get_current_user]

    response = client.get(
        ENDPOINT,
        headers=headers,
    )

    assert response.status_code == 401

    factory.assert_not_called()

    provider.get_option_chain.assert_not_called()


@pytest.mark.parametrize(
    "params",
    [
        {"quantity": 0},
        {"strike_count": 51},
        {"min_dte": 60, "max_dte": 7},
    ],
)
def test_invalid_parameters_precede_quality_evaluation(
    quality_api,
    params,
):
    client, provider, factory = quality_api

    provider.get_option_chain.return_value = (
        make_chain(delayed=True)
    )

    response = client.get(
        ENDPOINT,
        params=params,
    )

    assert response.status_code == 422

    factory.assert_not_called()

    provider.get_option_chain.assert_not_called()


# ============================================================
# OpenAPI documentation
# ============================================================


def test_quality_rejection_documented(quality_api):
    client, _, _ = quality_api

    response = client.get("/openapi.json")

    assert response.status_code == 200

    operation = response.json()["paths"][
        "/api/v1/opportunities/{symbol}"
    ]["get"]

    description = operation["responses"]["503"][
        "description"
    ]

    assert "market-data quality" in description

    assert "capacity" in description


def test_capacity_retry_header_remains_documented(
    quality_api,
):
    client, _, _ = quality_api

    operation = client.get("/openapi.json").json()[
        "paths"
    ][
        "/api/v1/opportunities/{symbol}"
    ]["get"]

    headers = operation["responses"]["503"]["headers"]

    assert "Retry-After" in headers

    assert (
        headers["Retry-After"]["schema"]["type"]
        == "integer"
    )

# ============================================================
# Successful response quality diagnostics
# ============================================================


QUALITY_FIELDS = {
    "original_contract_count",
    "eligible_contract_count",
    "rejected_contract_count",
    "contract_rejection_counts",
    "underlying_observation",
    "underlying_age_seconds",
    "chain_age_seconds",
    "max_chain_age_seconds",
    "max_underlying_age_seconds",
    "effective_max_quote_age_seconds",
}

QUALITY_RESPONSE_FIELDS = QUALITY_FIELDS | {
    "ingestion_report",
}


def make_diagnostic_quote(
    chain,
    symbol,
    *,
    strike=90.0,
    bid=1.0,
    ask=1.1,
    age=0,
    multiplier=100,
    volume=500,
    unknown_metadata=False,
):
    from app.data.options import (
        OptionContract,
        OptionQuote,
    )
    from app.data.contract_metadata import (
        OptionContractMetadata,
    )
    from tests.support.market_quality import (
        standard_contract_metadata,
    )

    metadata = (
        OptionContractMetadata()
        if unknown_metadata
        else standard_contract_metadata("SPY")
    )

    return OptionQuote(
        contract=OptionContract(
            underlying_symbol="SPY",
            contract_symbol=symbol,
            option_type="put",
            strike=strike,
            expiration=(
                fixture_expiration(chain.as_of)
            ),
            multiplier=multiplier,
            metadata=metadata,
        ),
        bid=bid,
        ask=ask,
        volume=volume,
        open_interest=2000,
        implied_volatility=0.25,
        quote_timestamp=(
            chain.as_of - timedelta(seconds=age)
        ),
        source="test",
    )


def with_contracts(chain, contracts):
    return chain.model_copy(
        update={"contracts": contracts}
    )


def successful_payload(
    quality_api,
    chain,
    **kwargs,
):
    response = request_chain(
        quality_api,
        chain,
        **kwargs,
    )

    assert response.status_code == 200, response.text

    payload = response.json()

    assert set(payload["quality"]) == QUALITY_RESPONSE_FIELDS

    expected_report = (
        chain.ingestion_report.model_dump(mode="json")
        if chain.ingestion_report is not None
        else None
    )

    assert (
        payload["quality"]["ingestion_report"]
        == expected_report
    )

    return payload


def test_success_contains_all_quality_fields(quality_api):
    payload = successful_payload(
        quality_api,
        make_chain(),
    )

    assert set(payload["quality"]) == QUALITY_RESPONSE_FIELDS
    assert payload["quality"]["ingestion_report"] is None


def test_empty_chain_quality_counts(quality_api):
    quality = successful_payload(
        quality_api,
        make_chain(),
    )["quality"]

    assert quality["original_contract_count"] == 0
    assert quality["eligible_contract_count"] == 0
    assert quality["rejected_contract_count"] == 0
    assert quality["contract_rejection_counts"] == []


def test_quality_verified_price_provenance(quality_api):
    chain = make_chain(
        reference_price=125.0,
        verified_price=101.25,
    )

    payload = successful_payload(
        quality_api,
        chain,
    )

    observation = payload["quality"][
        "underlying_observation"
    ]

    assert payload["underlying_price"] == 101.25

    assert observation == {
        "symbol": "SPY",
        "price": 101.25,
        "observed_at": (
            chain.underlying_observations[0]
            .observed_at.isoformat()
            .replace("+00:00", "Z")
        ),
        "basis": "last_trade",
        "source": "test",
        "is_delayed": False,
    }


def test_quality_snapshot_ages(quality_api):
    chain = make_chain(
        chain_age=2,
        observation_age=5,
    )

    payload = successful_payload(
        quality_api,
        chain,
    )

    quality = payload["quality"]

    evaluated_at = datetime.fromisoformat(
        payload["evaluated_at"]
    )

    assert quality["chain_age_seconds"] == pytest.approx(
        (evaluated_at - chain.as_of).total_seconds()
    )

    assert quality[
        "underlying_age_seconds"
    ] == pytest.approx(
        (
            evaluated_at
            - chain.underlying_observations[0].observed_at
        ).total_seconds()
    )


@pytest.mark.parametrize(
    "requested,effective",
    [
        (0, 0),
        (1, 1),
        (5, 5),
        (15, 15),
        (29.999, 29.999),
        (30, 30),
    ],
)
def test_success_reports_effective_quality_policy(
    quality_api,
    requested,
    effective,
):
    quality = successful_payload(
        quality_api,
        make_chain(),
        params={
            "max_quote_age_seconds": requested,
        },
    )["quality"]

    assert quality["max_chain_age_seconds"] == 30
    assert quality["max_underlying_age_seconds"] == 30

    assert (
        quality["effective_max_quote_age_seconds"]
        == effective
    )


def test_quality_mixed_contract_counts(quality_api):
    chain = make_chain()

    chain = with_contracts(
        chain,
        [
            make_diagnostic_quote(chain, "VALID"),
            make_diagnostic_quote(
                chain, "STALE", age=60
            ),
            make_diagnostic_quote(
                chain, "MINI", multiplier=10
            ),
        ],
    )

    payload = successful_payload(
        quality_api,
        chain,
    )

    quality = payload["quality"]

    assert payload["contract_count"] == 3
    assert quality["original_contract_count"] == 3
    assert quality["eligible_contract_count"] == 1
    assert quality["rejected_contract_count"] == 2

    assert quality["contract_rejection_counts"] == [
        {"reason": "option_quote_stale", "count": 1},
        {"reason": "unsupported_multiplier", "count": 1},
    ]


def test_quality_multiple_reasons_per_contract(
    quality_api,
):
    chain = make_chain()

    chain = with_contracts(
        chain,
        [
            make_diagnostic_quote(
                chain,
                "UNKNOWN_STALE",
                age=60,
                unknown_metadata=True,
            ),
        ],
    )

    quality = successful_payload(
        quality_api,
        chain,
    )["quality"]

    assert quality["rejected_contract_count"] == 1

    reasons = quality["contract_rejection_counts"]

    assert len(reasons) > 1

    assert sum(
        item["count"] for item in reasons
    ) > quality["rejected_contract_count"]

    assert all(
        item["count"] == 1 for item in reasons
    )

    assert {
        "reason": "option_quote_stale",
        "count": 1,
    } in reasons


def test_quality_aggregates_repeated_reasons(
    quality_api,
):
    chain = make_chain()

    chain = with_contracts(
        chain,
        [
            make_diagnostic_quote(
                chain,
                f"STALE_{index}",
                age=60,
            )
            for index in range(3)
        ],
    )

    payload = successful_payload(
        quality_api,
        chain,
    )

    quality = payload["quality"]

    assert quality["original_contract_count"] == 3
    assert quality["eligible_contract_count"] == 0
    assert quality["rejected_contract_count"] == 3

    assert quality["contract_rejection_counts"] == [
        {"reason": "option_quote_stale", "count": 3},
    ]

    assert payload["opportunities"] == []


def test_quality_eligible_is_not_scanner_eligible(
    quality_api,
):
    chain = make_chain()

    chain = with_contracts(
        chain,
        [
            make_diagnostic_quote(
                chain,
                "P90",
                strike=90,
                volume=0,
            ),
            make_diagnostic_quote(
                chain,
                "P95",
                strike=95,
                bid=1.5,
                ask=1.6,
                volume=0,
            ),
        ],
    )

    payload = successful_payload(
        quality_api,
        chain,
    )

    quality = payload["quality"]

    assert quality["eligible_contract_count"] == 2
    assert quality["rejected_contract_count"] == 0
    assert quality["contract_rejection_counts"] == []

    assert payload["candidate_count"] == 0
    assert payload["returned_count"] == 0


def test_quality_present_with_ranked_opportunities(
    quality_api,
):
    chain = make_chain()

    chain = with_contracts(
        chain,
        [
            make_diagnostic_quote(
                chain,
                "P90",
                strike=90,
            ),
            make_diagnostic_quote(
                chain,
                "P95",
                strike=95,
                bid=1.5,
                ask=1.6,
            ),
        ],
    )

    payload = successful_payload(
        quality_api,
        chain,
        params={
            "research_mode": True,
            "minimum_probability_of_profit": 0,
            "maximum_loss": 10000,
        },
    )

    assert payload["quality"][
        "eligible_contract_count"
    ] == 2

    assert payload["candidate_count"] == 1
    assert payload["eligible_count"] == 1
    assert payload["returned_count"] == 1

    assert len(payload["opportunities"]) == 1


def test_quality_required_in_openapi(quality_api):
    client, _, _ = quality_api

    document = client.get("/openapi.json").json()

    schemas = document["components"]["schemas"]

    discovery = schemas["OpportunityDiscoveryResponse"]

    assert "quality" in discovery["required"]

    assert discovery["properties"]["quality"]["$ref"].endswith(
        "/OpportunityQualitySummaryResponse"
    )


def test_all_quality_fields_required_in_openapi(
    quality_api,
):
    client, _, _ = quality_api

    schemas = client.get("/openapi.json").json()[
        "components"
    ]["schemas"]

    quality = schemas["OpportunityQualitySummaryResponse"]

    assert set(quality["required"]) == QUALITY_FIELDS

    assert set(quality["properties"]) == QUALITY_RESPONSE_FIELDS

    assert "ingestion_report" not in quality["required"]


def test_rejection_count_schema_documented(quality_api):
    client, _, _ = quality_api

    schemas = client.get("/openapi.json").json()[
        "components"
    ]["schemas"]

    rejection = schemas["ContractRejectionCountResponse"]

    assert set(rejection["required"]) == {
        "reason",
        "count",
    }

    assert rejection["properties"]["count"][
        "exclusiveMinimum"
    ] == 0

# ============================================================
# Public API freshness policy boundaries
# ============================================================


@pytest.mark.parametrize(
    "requested_age",
    [
        -1,
        -0.001,
        30.001,
        31,
        60,
        120,
        300,
        301,
        1000000,
        "nan",
        "inf",
        "-inf",
        "invalid",
    ],
)
def test_invalid_quote_age_never_reaches_provider(
    quality_api,
    requested_age,
):
    client, provider, factory = quality_api

    with patch(SCANNER_PATH) as scanner:
        response = client.get(
            ENDPOINT,
            params={
                "max_quote_age_seconds": requested_age,
            },
        )

        assert response.status_code == 422

        detail = response.json()["detail"]

        assert any(
            error["loc"][-1] == "max_quote_age_seconds"
            for error in detail
        )

        factory.assert_not_called()
        provider.get_option_chain.assert_not_called()
        scanner.assert_not_called()


def test_default_api_quote_age_policy(quality_api):
    payload = successful_payload(
        quality_api,
        make_chain(),
    )

    quality = payload["quality"]

    assert quality["effective_max_quote_age_seconds"] == 30
    assert quality["max_chain_age_seconds"] == 30
    assert quality["max_underlying_age_seconds"] == 30


def test_quote_age_openapi_boundaries(quality_api):
    client, _, _ = quality_api

    response = client.get("/openapi.json")

    assert response.status_code == 200

    operation = response.json()["paths"][
        "/api/v1/opportunities/{symbol}"
    ]["get"]

    parameter = next(
        parameter
        for parameter in operation["parameters"]
        if parameter["name"] == "max_quote_age_seconds"
    )

    assert parameter["in"] == "query"
    assert parameter["required"] is False

    schema = parameter["schema"]

    assert schema["type"] == "number"
    assert schema["minimum"] == 0
    assert schema["maximum"] == 30
    assert schema["default"] == 30


def test_invalid_quote_age_does_not_prevent_recovery(
    quality_api,
):
    client, provider, factory = quality_api

    rejected = client.get(
        ENDPOINT,
        params={"max_quote_age_seconds": 60},
    )

    assert rejected.status_code == 422

    factory.assert_not_called()
    provider.get_option_chain.assert_not_called()

    recovered = request_chain(
        quality_api,
        make_chain(),
        params={"max_quote_age_seconds": 30},
    )

    assert recovered.status_code == 200

    factory.assert_called_once_with()
    provider.get_option_chain.assert_called_once()

    assert recovered.json()["quality"][
        "effective_max_quote_age_seconds"
    ] == 30


# ============================================================
# Provider ingestion report HTTP integration
# ============================================================


def make_ingestion_chain(
    chain,
    contracts,
    *,
    excluded=0,
    quarantined=1,
):
    from app.data.option_ingestion import (
        OptionChainIngestionReport,
        OptionQuoteRejectionReason,
        RejectedOptionQuote,
    )

    rejected_quotes = tuple(
        RejectedOptionQuote(
            contract_symbol=f"QUARANTINED{index}",
            reasons=(
                OptionQuoteRejectionReason.CROSSED_MARKET,
            ),
            observed_bid=2.0,
            observed_ask=1.0,
        )
        for index in range(quarantined)
    )

    raw_count = (
        len(contracts)
        + excluded
        + quarantined
    )

    report = OptionChainIngestionReport(
        provider_reported_contract_count=raw_count,
        raw_contract_count=raw_count,
        excluded_contract_count=excluded,
        normalized_contract_count=len(contracts),
        rejected_quotes=rejected_quotes,
    )

    return OptionChain.model_validate(
        {
            **chain.model_dump(),
            "contracts": contracts,
            "ingestion_report": report,
        }
    )


def test_http_preserves_populated_ingestion_report(
    quality_api,
):
    chain = make_chain()

    chain = make_ingestion_chain(
        chain,
        [
            make_diagnostic_quote(chain, "P90"),
        ],
        excluded=2,
        quarantined=1,
    )

    payload = successful_payload(
        quality_api,
        chain,
    )

    quality = payload["quality"]
    report = quality["ingestion_report"]

    assert payload["contract_count"] == 1
    assert quality["original_contract_count"] == 1
    assert quality["eligible_contract_count"] == 1
    assert quality["rejected_contract_count"] == 0

    assert report["provider_reported_contract_count"] == 4
    assert report["raw_contract_count"] == 4
    assert report["excluded_contract_count"] == 2
    assert report["normalized_contract_count"] == 1

    assert report["rejected_quotes"] == [
        {
            "contract_symbol": "QUARANTINED0",
            "reasons": ["crossed_market"],
            "observed_bid": 2.0,
            "observed_ask": 1.0,
        }
    ]


def test_http_separates_ingestion_and_quality_rejections(
    quality_api,
):
    chain = make_chain()

    chain = make_ingestion_chain(
        chain,
        [
            make_diagnostic_quote(
                chain,
                "P90",
                strike=90.0,
            ),
            make_diagnostic_quote(
                chain,
                "P95",
                strike=95.0,
                age=60,
            ),
        ],
        excluded=1,
        quarantined=2,
    )

    payload = successful_payload(
        quality_api,
        chain,
    )

    quality = payload["quality"]
    report = quality["ingestion_report"]

    assert payload["contract_count"] == 2
    assert quality["original_contract_count"] == 2
    assert quality["eligible_contract_count"] == 1
    assert quality["rejected_contract_count"] == 1

    assert quality["contract_rejection_counts"] == [
        {
            "reason": "option_quote_stale",
            "count": 1,
        }
    ]

    assert report["raw_contract_count"] == 5
    assert report["excluded_contract_count"] == 1
    assert report["normalized_contract_count"] == 2
    assert len(report["rejected_quotes"]) == 2

    assert report["raw_contract_count"] == (
        report["excluded_contract_count"]
        + len(report["rejected_quotes"])
        + quality["eligible_contract_count"]
        + quality["rejected_contract_count"]
    )


def test_http_preserves_all_quarantined_chain(
    quality_api,
):
    chain = make_ingestion_chain(
        make_chain(),
        [],
        quarantined=3,
    )

    payload = successful_payload(
        quality_api,
        chain,
    )

    assert payload["contract_count"] == 0
    assert payload["candidate_count"] == 0
    assert payload["eligible_count"] == 0
    assert payload["returned_count"] == 0
    assert payload["opportunities"] == []

    quality = payload["quality"]
    report = quality["ingestion_report"]

    assert quality["original_contract_count"] == 0
    assert quality["eligible_contract_count"] == 0
    assert quality["rejected_contract_count"] == 0
    assert quality["contract_rejection_counts"] == []

    assert report["raw_contract_count"] == 3
    assert report["normalized_contract_count"] == 0
    assert len(report["rejected_quotes"]) == 3


def test_http_preserves_empty_ingestion_report(
    quality_api,
):
    chain = make_ingestion_chain(
        make_chain(),
        [],
        quarantined=0,
    )

    payload = successful_payload(
        quality_api,
        chain,
    )

    report = payload["quality"]["ingestion_report"]

    assert report is not None
    assert report["raw_contract_count"] == 0
    assert report["normalized_contract_count"] == 0
    assert report["excluded_contract_count"] == 0
    assert report["rejected_quotes"] == []


def test_http_rejects_oversized_raw_ingestion_population(
    quality_api,
):
    from app.services.opportunity_limits import (
        DEFAULT_OPPORTUNITY_LIMITS,
    )

    chain = make_ingestion_chain(
        make_chain(),
        [],
        excluded=DEFAULT_OPPORTUNITY_LIMITS.max_contracts,
        quarantined=1,
    )

    with patch(SCANNER_PATH) as scanner:
        response = request_chain(
            quality_api,
            chain,
        )

    assert response.status_code == 422, response.text

    assert response.json()["detail"] == (
        "Opportunity discovery exceeds the computational "
        "budget. Narrow the expiration range or strike count."
    )

    scanner.assert_not_called()


def test_http_authentication_precedes_ingestion_discovery(
    quality_api,
):
    client, provider, factory = quality_api

    provider.get_option_chain.return_value = (
        make_ingestion_chain(
            make_chain(),
            [],
            quarantined=1,
        )
    )

    del app.dependency_overrides[get_current_user]

    response = client.get(ENDPOINT)

    assert response.status_code == 401

    factory.assert_not_called()
    provider.get_option_chain.assert_not_called()


def test_stale_observation_header(quality_api):
    chain = make_chain(observation_age=3600)
    response = request_chain(quality_api, chain)
    assert_quality_error(response)
    assert response.headers["X-Discovery-Stale-At"] == chain.underlying_observations[0].observed_at.isoformat()
    assert "X-Discovery-Stale-At" not in request_chain(quality_api, make_chain(delayed=True)).headers


def test_session_hints(monkeypatch):
    from app.api.routes import opportunities

    def hint(value):
        return opportunities._session_headers(datetime.fromisoformat(value))

    assert hint("2026-12-14T01:50:14+00:00") == {
        "X-Discovery-Session": "closed", "X-Discovery-Next-Open": "2026-12-14T14:30:00+00:00"}
    assert hint("2026-12-14T14:30:00+00:00") == {"X-Discovery-Session": "open"}
    assert hint("2026-11-27T18:00:00+00:00")["X-Discovery-Next-Open"] == "2026-11-30T14:30:00+00:00"

    def unavailable(*args):
        raise opportunities.MarketCalendarError()

    monkeypatch.setattr(opportunities, "get_market_session", unavailable)
    assert hint("2026-12-14T14:30:00+00:00") == {}
