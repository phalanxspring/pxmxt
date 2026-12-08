"""Option-chain ingestion accounting integration tests."""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.data.option_ingestion import (
    OptionChainIngestionReport,
    OptionQuoteRejectionReason,
    RejectedOptionQuote,
)
from app.data.options import OptionChain

from test_schwab_response_integrity import (
    make_chain_payload,
    make_provider,
)


def make_chain():
    """Construct a legacy chain without ingestion diagnostics."""
    provider, _ = make_provider(make_chain_payload())
    chain = provider.get_option_chain("SPY")

    values = chain.model_dump()
    values.pop("ingestion_report")

    return OptionChain.model_validate(values)


def attach_report(chain, report):
    values = chain.model_dump()
    values["ingestion_report"] = report
    return OptionChain.model_validate(values)


def make_rejection(symbol="SPY   270108P00720000"):
    return RejectedOptionQuote(
        contract_symbol=symbol,
        reasons=(
            OptionQuoteRejectionReason.CROSSED_MARKET,
        ),
        observed_bid=10.1,
        observed_ask=10.0,
    )


def test_legacy_chain_without_ingestion_report():
    chain = make_chain()

    assert chain.ingestion_report is None


def test_valid_ingestion_report():
    chain = make_chain()

    report = OptionChainIngestionReport(
        provider_reported_contract_count=1,
        raw_contract_count=1,
        excluded_contract_count=0,
        normalized_contract_count=1,
    )

    result = attach_report(chain, report)

    assert result.ingestion_report == report
    assert len(result.contracts) == 1


def test_chain_with_quarantined_contract():
    chain = make_chain()

    report = OptionChainIngestionReport(
        provider_reported_contract_count=2,
        raw_contract_count=2,
        excluded_contract_count=0,
        normalized_contract_count=1,
        rejected_quotes=(make_rejection(),),
    )

    result = attach_report(chain, report)

    assert result.ingestion_report.quarantined_contract_count == 1
    assert len(result.contracts) == 1


@pytest.mark.parametrize("count", [0, 2, 10])
def test_normalized_count_mismatch(count):
    chain = make_chain()

    report = OptionChainIngestionReport(
        raw_contract_count=count,
        excluded_contract_count=0,
        normalized_contract_count=count,
    )

    with pytest.raises(
        ValidationError,
        match="normalized contract count",
    ):
        attach_report(chain, report)


def test_normalized_and_quarantined_identity_overlap():
    chain = make_chain()

    symbol = chain.contracts[0].contract.contract_symbol

    report = OptionChainIngestionReport(
        raw_contract_count=2,
        excluded_contract_count=0,
        normalized_contract_count=1,
        rejected_quotes=(make_rejection(symbol),),
    )

    with pytest.raises(
        ValidationError,
        match="both normalized and quarantined",
    ):
        attach_report(chain, report)


def test_all_contracts_quarantined():
    report = OptionChainIngestionReport(
        raw_contract_count=1,
        excluded_contract_count=0,
        normalized_contract_count=0,
        rejected_quotes=(make_rejection(),),
    )

    chain = OptionChain(
        underlying_symbol="SPY",
        underlying_price=720.70,
        as_of=datetime.now(timezone.utc),
        contracts=[],
        ingestion_report=report,
    )

    assert len(chain.contracts) == 0
    assert chain.ingestion_report.quarantined_contract_count == 1


def test_ingestion_report_json_round_trip():
    chain = make_chain()

    report = OptionChainIngestionReport(
        raw_contract_count=3,
        excluded_contract_count=1,
        normalized_contract_count=1,
        rejected_quotes=(make_rejection(),),
    )

    original = attach_report(chain, report)

    restored = OptionChain.model_validate_json(
        original.model_dump_json()
    )

    assert restored == original
    assert restored.ingestion_report.in_scope_contract_count == 2


def test_attaching_report_preserves_original_chain():
    chain = make_chain()

    report = OptionChainIngestionReport(
        raw_contract_count=1,
        excluded_contract_count=0,
        normalized_contract_count=1,
    )

    result = attach_report(chain, report)

    assert chain.ingestion_report is None
    assert result.ingestion_report == report
    assert result.contracts == chain.contracts
