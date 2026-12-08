"""Summarize validated opportunity discovery market data."""

from collections import Counter
from dataclasses import dataclass

from app.data.market_data_quality import (
    MarketDataQualityConfig,
)
from app.data.option_ingestion import (
    OptionChainIngestionReport,
)
from app.data.underlying_price import (
    UnderlyingPriceObservation,
)
from app.services.opportunity_input import (
    PreparedOpportunityInput,
)


@dataclass(frozen=True)
class ContractRejectionCount:
    """Number of contracts affected by one rejection reason."""

    reason: str
    count: int


@dataclass(frozen=True)
class OpportunityQualitySummary:
    """Quality diagnostics for a successful discovery snapshot."""

    original_contract_count: int
    eligible_contract_count: int
    rejected_contract_count: int

    contract_rejection_counts: tuple[
        ContractRejectionCount, ...
    ]

    underlying_observation: UnderlyingPriceObservation

    underlying_age_seconds: float
    chain_age_seconds: float

    max_chain_age_seconds: float
    max_underlying_age_seconds: float
    effective_max_quote_age_seconds: float

    ingestion_report: OptionChainIngestionReport | None = None


def summarize_opportunity_quality(
    prepared: PreparedOpportunityInput,
) -> OpportunityQualitySummary:
    """Summarize diagnostics using the applied quality policy."""

    if not isinstance(
        prepared, PreparedOpportunityInput
    ):
        raise TypeError(
            "Expected PreparedOpportunityInput."
        )

    config = prepared.quality_config

    if not isinstance(
        config, MarketDataQualityConfig
    ):
        raise TypeError(
            "Expected MarketDataQualityConfig."
        )

    quality = prepared.chain_quality

    if not quality.eligible:
        raise ValueError(
            "Cannot summarize an ineligible chain."
        )

    observation = quality.selected_observation

    if observation is None:
        raise ValueError(
            "Selected underlying observation is required."
        )

    original_count = prepared.original_contract_count

    eligible_count = prepared.eligible_contract_count

    rejected_count = prepared.rejected_contract_count

    if (
        original_count < 0
        or eligible_count < 0
        or rejected_count < 0
        or original_count
        != len(prepared.contract_assessments)
        or eligible_count != len(prepared.chain.contracts)
    ):
        raise ValueError(
            "Inconsistent prepared contract counts."
        )

    ingestion_report = prepared.ingestion_report

    if ingestion_report is not None:
        if not isinstance(
            ingestion_report, OptionChainIngestionReport
        ):
            raise TypeError(
                "Expected OptionChainIngestionReport."
            )

        if (
            ingestion_report.normalized_contract_count
            != original_count
        ):
            raise ValueError(
                "Ingestion report normalized contract count "
                "does not match prepared contract count."
            )

        quarantined_symbols = {
            quote.contract_symbol
            for quote in ingestion_report.rejected_quotes
        }

        assessed_symbols = {
            assessment.contract_symbol
            for assessment in prepared.contract_assessments
        }

        if quarantined_symbols & assessed_symbols:
            raise ValueError(
                "Quarantined contracts cannot appear "
                "in analytical contract assessments."
            )

    if observation.price != prepared.chain.underlying_price:
        raise ValueError(
            "Selected observation does not match "
            "the analytical underlying price."
        )

    underlying_age = (
        quality.evaluated_at - observation.observed_at
    ).total_seconds()

    chain_age = quality.chain_age_seconds

    if not (
        0.0
        <= underlying_age
        <= config.max_underlying_age_seconds
    ):
        raise ValueError(
            "Underlying observation age exceeds "
            "the supplied quality configuration."
        )

    if not (
        0.0
        <= chain_age
        <= config.max_chain_age_seconds
    ):
        raise ValueError(
            "Chain age exceeds the supplied "
            "quality configuration."
        )

    rejection_counts: Counter[str] = Counter()

    for assessment in prepared.contract_assessments:

        if assessment.eligible:
            if not (
                0.0
                <= assessment.quote_quality.age_seconds
                <= config.max_option_quote_age_seconds
            ):
                raise ValueError(
                    "Eligible quote age exceeds "
                    "the supplied quality configuration."
                )

            continue

        reasons = {
            reason.value
            for reason in (
                assessment.contract_eligibility.reasons
                + assessment.quote_quality.reasons
            )
        }

        if not reasons:
            raise ValueError(
                "Rejected contract has no rejection reason."
            )

        rejection_counts.update(reasons)

    ordered_counts = tuple(
        ContractRejectionCount(
            reason=reason,
            count=count,
        )
        for reason, count in sorted(
            rejection_counts.items(),
            key=lambda item: (
                -item[1],
                item[0],
            ),
        )
    )

    return OpportunityQualitySummary(
        original_contract_count=original_count,
        eligible_contract_count=eligible_count,
        rejected_contract_count=rejected_count,
        contract_rejection_counts=ordered_counts,
        ingestion_report=ingestion_report,
        underlying_observation=observation,
        underlying_age_seconds=underlying_age,
        chain_age_seconds=chain_age,
        max_chain_age_seconds=(
            config.max_chain_age_seconds
        ),
        max_underlying_age_seconds=(
            config.max_underlying_age_seconds
        ),
        effective_max_quote_age_seconds=(
            config.max_option_quote_age_seconds
        ),
    )
