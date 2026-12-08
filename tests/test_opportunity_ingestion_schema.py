from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.data.option_ingestion import (
    OptionChainIngestionReport,
    RejectedOptionQuote,
)
from app.schemas.opportunities import (
    OpportunityQualitySummaryResponse,
)


NOW = datetime(2026, 12, 7, 20, 0, tzinfo=timezone.utc)


def make_report():
    return OptionChainIngestionReport(
        provider_reported_contract_count=5,
        raw_contract_count=5,
        excluded_contract_count=1,
        normalized_contract_count=3,
        rejected_quotes=(
            RejectedOptionQuote(
                contract_symbol="SPY   270108C00720000",
                reasons=("crossed_market",),
                observed_bid=10.2,
                observed_ask=10.1,
            ),
        ),
    )


def make_quality_payload():
    return {
        "original_contract_count": 3,
        "eligible_contract_count": 2,
        "rejected_contract_count": 1,
        "contract_rejection_counts": (
            {
                "reason": "option_quote_stale",
                "count": 1,
            },
        ),
        "underlying_observation": {
            "symbol": "SPY",
            "price": 720.0,
            "observed_at": NOW,
            "basis": "last_trade",
            "source": "test",
            "is_delayed": False,
        },
        "underlying_age_seconds": 0.0,
        "chain_age_seconds": 0.0,
        "max_chain_age_seconds": 30.0,
        "max_underlying_age_seconds": 30.0,
        "effective_max_quote_age_seconds": 30.0,
    }


def test_quality_response_preserves_ingestion_report():
    payload = make_quality_payload()
    report = make_report()
    payload["ingestion_report"] = report

    response = OpportunityQualitySummaryResponse.model_validate(
        payload
    )

    assert response.ingestion_report == report


def test_quality_response_serializes_ingestion_report():
    payload = make_quality_payload()
    report = make_report()
    payload["ingestion_report"] = report

    response = OpportunityQualitySummaryResponse.model_validate(
        payload
    )

    serialized = response.model_dump(mode="json")

    assert serialized["ingestion_report"] == (
        report.model_dump(mode="json")
    )


def test_quality_response_ingestion_json_round_trip():
    payload = make_quality_payload()
    payload["ingestion_report"] = make_report()

    response = OpportunityQualitySummaryResponse.model_validate(
        payload
    )

    restored = (
        OpportunityQualitySummaryResponse.model_validate_json(
            response.model_dump_json()
        )
    )

    assert restored == response
    assert restored.ingestion_report == make_report()


@pytest.mark.parametrize("explicit_null", [False, True])
def test_quality_response_supports_legacy_providers(
    explicit_null,
):
    payload = make_quality_payload()

    if explicit_null:
        payload["ingestion_report"] = None

    response = OpportunityQualitySummaryResponse.model_validate(
        payload
    )

    assert response.ingestion_report is None
    assert response.model_dump()["ingestion_report"] is None


@pytest.mark.parametrize("normalized_count", [2, 4])
def test_quality_response_rejects_ingestion_count_mismatch(
    normalized_count,
):
    payload = make_quality_payload()

    report = make_report().model_dump()
    report["normalized_contract_count"] = normalized_count
    report["raw_contract_count"] = normalized_count + 2
    report["provider_reported_contract_count"] = (
        normalized_count + 2
    )

    payload["ingestion_report"] = report

    with pytest.raises(ValidationError):
        OpportunityQualitySummaryResponse.model_validate(
            payload
        )


def test_quality_response_rejects_invalid_ingestion_accounting():
    payload = make_quality_payload()

    report = make_report().model_dump()
    report["raw_contract_count"] = 100
    report["provider_reported_contract_count"] = 100

    payload["ingestion_report"] = report

    with pytest.raises(ValidationError):
        OpportunityQualitySummaryResponse.model_validate(
            payload
        )


def test_quality_response_keeps_rejection_counts_separate():
    payload = make_quality_payload()
    payload["ingestion_report"] = make_report()

    response = OpportunityQualitySummaryResponse.model_validate(
        payload
    )

    assert response.original_contract_count == 3
    assert response.eligible_contract_count == 2
    assert response.rejected_contract_count == 1

    report = response.ingestion_report

    assert report.raw_contract_count == 5
    assert report.excluded_contract_count == 1
    assert report.quarantined_contract_count == 1
    assert report.normalized_contract_count == 3


def test_quality_response_supports_all_quarantined_contracts():
    payload = make_quality_payload()

    payload.update(
        original_contract_count=0,
        eligible_contract_count=0,
        rejected_contract_count=0,
        contract_rejection_counts=(),
        ingestion_report=OptionChainIngestionReport(
            provider_reported_contract_count=1,
            raw_contract_count=1,
            excluded_contract_count=0,
            normalized_contract_count=0,
            rejected_quotes=make_report().rejected_quotes,
        ),
    )

    response = OpportunityQualitySummaryResponse.model_validate(
        payload
    )

    assert response.original_contract_count == 0
    assert response.eligible_contract_count == 0
    assert response.rejected_contract_count == 0
    assert response.ingestion_report.quarantined_contract_count == 1


def test_quality_schema_documents_optional_ingestion_report():
    schema = OpportunityQualitySummaryResponse.model_json_schema()

    assert "ingestion_report" in schema["properties"]
    assert "ingestion_report" not in schema.get("required", [])
