"""Tests for opportunity discovery ingestion provenance."""

from unittest.mock import Mock

import pytest

from app.data.option_ingestion import (
    OptionChainIngestionReport,
    OptionQuoteRejectionReason,
    RejectedOptionQuote,
)
from app.data.options import OptionChain
from app.services import opportunity_discovery
from app.services.opportunity_input import (
    prepare_opportunity_input,
)
from app.services.opportunity_limits import (
    OpportunityResourceLimitError,
    OpportunityResourceLimits,
)
from tests.test_opportunity_discovery_limits import (
    NOW,
    discover,
    make_chain,
    make_service,
)


def make_reported_chain(
    count=3,
    *,
    excluded=2,
    quarantined=1,
    age_seconds=0,
):
    """Create a chain with reconciled provider accounting."""

    chain = make_chain(
        count,
        age_seconds=age_seconds,
    )

    rejected_quotes = tuple(
        RejectedOptionQuote(
            contract_symbol=f"REJECTED{index}",
            reasons=(
                OptionQuoteRejectionReason.CROSSED_MARKET,
            ),
            observed_bid=2.0,
            observed_ask=1.0,
        )
        for index in range(quarantined)
    )

    raw_count = count + excluded + quarantined

    report = OptionChainIngestionReport(
        provider_reported_contract_count=raw_count,
        raw_contract_count=raw_count,
        excluded_contract_count=excluded,
        normalized_contract_count=count,
        rejected_quotes=rejected_quotes,
    )

    return OptionChain.model_validate(
        {
            **chain.model_dump(),
            "ingestion_report": report,
        }
    )


def test_preparation_preserves_ingestion_report():
    chain = make_reported_chain()

    prepared = prepare_opportunity_input(
        chain,
        evaluated_at=NOW,
    )

    assert prepared.ingestion_report == (
        chain.ingestion_report
    )


def test_preparation_supports_missing_ingestion_report():
    prepared = prepare_opportunity_input(
        make_chain(3),
        evaluated_at=NOW,
    )

    assert prepared.ingestion_report is None


def test_preparation_preserves_normalized_count_semantics():
    chain = make_reported_chain()

    prepared = prepare_opportunity_input(
        chain,
        evaluated_at=NOW,
    )

    assert prepared.original_contract_count == 3
    assert prepared.eligible_contract_count == 3
    assert prepared.rejected_contract_count == 0


def test_analytical_chain_does_not_claim_provider_accounting():
    chain = make_reported_chain(
        age_seconds=60,
    )

    prepared = prepare_opportunity_input(
        chain,
        evaluated_at=NOW,
    )

    assert prepared.chain.contracts == []
    assert prepared.chain.ingestion_report is None

    assert prepared.ingestion_report == (
        chain.ingestion_report
    )

    assert prepared.original_contract_count == 3
    assert prepared.rejected_contract_count == 3


def test_preparation_does_not_modify_provider_snapshot():
    chain = make_reported_chain(
        age_seconds=60,
    )

    before = chain.model_dump()

    prepare_opportunity_input(
        chain,
        evaluated_at=NOW,
    )

    assert chain.model_dump() == before


def test_preparation_preserves_all_quarantined_report():
    chain = make_reported_chain(
        count=0,
        excluded=0,
        quarantined=3,
    )

    prepared = prepare_opportunity_input(
        chain,
        evaluated_at=NOW,
    )

    assert prepared.original_contract_count == 0
    assert prepared.eligible_contract_count == 0
    assert prepared.rejected_contract_count == 0

    assert prepared.ingestion_report.raw_contract_count == 3
    assert (
        prepared.ingestion_report.quarantined_contract_count
        == 3
    )


@pytest.mark.parametrize("limit", [6, 7])
def test_discovery_accepts_raw_count_within_limit(limit):
    service, _ = make_service(
        make_reported_chain(),
        limits=OpportunityResourceLimits(
            max_contracts=limit,
        ),
    )

    result = discover(service)

    assert result.contract_count == 3
    assert result.candidate_count == 3


@pytest.mark.parametrize(
    ("excluded", "quarantined"),
    [
        (3, 0),
        (0, 3),
        (2, 1),
    ],
)
def test_discovery_enforces_raw_contract_limit(
    excluded,
    quarantined,
):
    service, _ = make_service(
        make_reported_chain(
            excluded=excluded,
            quarantined=quarantined,
        ),
        limits=OpportunityResourceLimits(
            max_contracts=5,
        ),
    )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="6 contracts.*limit of 5",
    ):
        discover(service)


def test_oversized_raw_chain_never_reaches_preparation(
    monkeypatch,
):
    preparation = Mock(
        side_effect=AssertionError(
            "Oversized raw chains must not be prepared."
        )
    )

    monkeypatch.setattr(
        opportunity_discovery,
        "prepare_opportunity_input",
        preparation,
    )

    service, _ = make_service(
        make_reported_chain(),
        limits=OpportunityResourceLimits(
            max_contracts=5,
        ),
    )

    with pytest.raises(OpportunityResourceLimitError):
        discover(service)

    preparation.assert_not_called()


def test_all_quarantined_chain_cannot_bypass_raw_limit():
    service, _ = make_service(
        make_reported_chain(
            count=0,
            excluded=0,
            quarantined=6,
        ),
        limits=OpportunityResourceLimits(
            max_contracts=5,
        ),
    )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="6 contracts.*limit of 5",
    ):
        discover(service)


def test_discovery_preserves_normalized_result_count():
    service, _ = make_service(
        make_reported_chain(),
    )

    result = discover(service)

    assert result.contract_count == 3
    assert result.quality.original_contract_count == 3
    assert result.quality.eligible_contract_count == 3


def test_quarantined_contracts_never_reach_scanner(
    monkeypatch,
):
    original_scanner = (
        opportunity_discovery.scan_opportunities
    )

    scanner = Mock(wraps=original_scanner)

    monkeypatch.setattr(
        opportunity_discovery,
        "scan_opportunities",
        scanner,
    )

    chain = make_reported_chain()

    service, _ = make_service(chain)

    discover(service)

    scanner.assert_called_once()

    analytical_chain = scanner.call_args.args[0]

    assert len(analytical_chain.contracts) == 3

    assert {
        quote.contract.contract_symbol
        for quote in analytical_chain.contracts
    } == {
        quote.contract.contract_symbol
        for quote in chain.contracts
    }

    assert analytical_chain.ingestion_report is None


def test_discovery_quality_retains_ingestion_report():
    chain = make_reported_chain()
    service, _ = make_service(chain)

    result = discover(service)

    assert result.quality.ingestion_report is not None
    assert result.quality.ingestion_report == chain.ingestion_report

    report = result.quality.ingestion_report

    assert report.normalized_contract_count == result.contract_count
    assert report.raw_contract_count == (
        report.excluded_contract_count
        + report.normalized_contract_count
        + report.quarantined_contract_count
    )


def test_discovery_quality_reconciles_normalized_contracts():
    chain = make_reported_chain()
    service, _ = make_service(chain)

    result = discover(service)
    quality = result.quality

    assert quality.ingestion_report.normalized_contract_count == (
        quality.eligible_contract_count
        + quality.rejected_contract_count
    )


def test_quality_summary_supports_legacy_provider():
    service, _ = make_service(make_chain(3))

    result = discover(service)

    assert result.quality.ingestion_report is None


def test_quality_summary_preserves_all_quarantined_report():
    chain = make_reported_chain(
        count=0,
        excluded=0,
        quarantined=3,
    )

    service, _ = make_service(chain)

    result = discover(service)

    assert result.contract_count == 0
    assert result.candidate_count == 0
    assert result.returned_count == 0

    assert result.quality.original_contract_count == 0
    assert result.quality.eligible_contract_count == 0
    assert result.quality.rejected_contract_count == 0

    report = result.quality.ingestion_report

    assert report == chain.ingestion_report
    assert report.raw_contract_count == 3
    assert report.quarantined_contract_count == 3


def test_quality_summary_rejects_inconsistent_ingestion_count():
    from dataclasses import replace

    from app.services.opportunity_diagnostics import (
        summarize_opportunity_quality,
    )

    prepared = prepare_opportunity_input(
        make_reported_chain(count=3),
        evaluated_at=NOW,
    )

    inconsistent = replace(
        prepared,
        ingestion_report=make_reported_chain(
            count=4,
        ).ingestion_report,
    )

    with pytest.raises(
        ValueError,
        match="normalized contract count",
    ):
        summarize_opportunity_quality(inconsistent)


def test_quality_summary_rejects_quarantine_identity_overlap():
    from dataclasses import replace

    from app.services.opportunity_diagnostics import (
        summarize_opportunity_quality,
    )

    prepared = prepare_opportunity_input(
        make_reported_chain(),
        evaluated_at=NOW,
    )

    symbol = prepared.contract_assessments[0].contract_symbol

    report = OptionChainIngestionReport(
        provider_reported_contract_count=4,
        raw_contract_count=4,
        excluded_contract_count=0,
        normalized_contract_count=3,
        rejected_quotes=(
            RejectedOptionQuote(
                contract_symbol=symbol,
                reasons=(
                    OptionQuoteRejectionReason.CROSSED_MARKET,
                ),
                observed_bid=2.0,
                observed_ask=1.0,
            ),
        ),
    )

    inconsistent = replace(
        prepared,
        ingestion_report=report,
    )

    with pytest.raises(
        ValueError,
        match="Quarantined contracts cannot appear",
    ):
        summarize_opportunity_quality(inconsistent)
