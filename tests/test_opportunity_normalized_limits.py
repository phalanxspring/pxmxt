"""Defensive normalized-contract resource protection."""

from unittest.mock import Mock

import pytest

from app.data.option_ingestion import (
    OptionChainIngestionReport,
)
from app.data.options import OptionChain
from app.services import opportunity_discovery
from app.services.opportunity_limits import (
    OpportunityResourceLimitError,
    OpportunityResourceLimits,
)
from tests.test_opportunity_discovery_limits import (
    discover,
    make_chain,
    make_service,
)


def make_reported_chain(count):
    chain = make_chain(count)

    report = OptionChainIngestionReport(
        provider_reported_contract_count=count,
        raw_contract_count=count,
        excluded_contract_count=0,
        normalized_contract_count=count,
    )

    return OptionChain.model_validate({
        **chain.model_dump(),
        "ingestion_report": report,
    })


def make_inconsistent_chain(method):
    chain = make_reported_chain(3)
    additional_contract = make_chain(4).contracts[-1]

    if method == "list_mutation":
        chain.contracts.append(
            additional_contract
        )

        return chain

    if method == "unchecked_model_copy":
        return chain.model_copy(
            update={
                "contracts": [
                    *chain.contracts,
                    additional_contract,
                ],
            }
        )

    raise ValueError("Unknown construction method.")


@pytest.mark.parametrize(
    "method",
    [
        "list_mutation",
        "unchecked_model_copy",
    ],
)
def test_normalized_count_independently_enforced(
    method,
):
    chain = make_inconsistent_chain(method)

    assert len(chain.contracts) == 4

    assert (
        chain.ingestion_report.raw_contract_count
        == 3
    )

    service, provider = make_service(
        chain,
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


@pytest.mark.parametrize(
    "method",
    [
        "list_mutation",
        "unchecked_model_copy",
    ],
)
def test_oversized_normalized_chain_never_reaches_quality(
    monkeypatch,
    method,
):
    prepare = Mock(
        side_effect=AssertionError(
            "Oversized normalized chain must not "
            "reach quality preparation."
        )
    )

    monkeypatch.setattr(
        opportunity_discovery,
        "prepare_opportunity_input",
        prepare,
    )

    service, _ = make_service(
        make_inconsistent_chain(method),
        limits=OpportunityResourceLimits(
            max_contracts=3,
        ),
    )

    with pytest.raises(
        OpportunityResourceLimitError
    ):
        discover(service)

    prepare.assert_not_called()


@pytest.mark.parametrize("count", [2, 3])
def test_consistent_reported_chain_within_budget(
    count,
):
    service, _ = make_service(
        make_reported_chain(count),
        limits=OpportunityResourceLimits(
            max_contracts=3,
        ),
    )

    result = discover(service)

    assert result.contract_count == count

    assert (
        result.quality.original_contract_count
        == count
    )


def test_legacy_chain_without_report_remains_supported():
    chain = make_chain(3)

    assert chain.ingestion_report is None

    service, _ = make_service(
        chain,
        limits=OpportunityResourceLimits(
            max_contracts=3,
        ),
    )

    result = discover(service)

    assert result.contract_count == 3


def test_legacy_oversized_chain_remains_rejected():
    service, _ = make_service(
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
