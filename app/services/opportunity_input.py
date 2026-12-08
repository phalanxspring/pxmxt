"""Prepare validated market data for opportunity discovery."""

from dataclasses import dataclass
from datetime import datetime

from app.data.contract_eligibility import (
    ContractEligibilityResult,
    evaluate_contract_eligibility,
)
from app.data.market_data_quality import (
    ChainQualityResult,
    MarketDataQualityConfig,
    QuoteQualityResult,
    evaluate_chain_quality,
    evaluate_quote_quality,
)
from app.data.option_ingestion import (
    OptionChainIngestionReport,
)
from app.data.options import OptionChain
from app.services.opportunity_quality import (
    OpportunityMarketDataQualityError,
)


@dataclass(frozen=True)
class OpportunityContractAssessment:
    """Compatibility and freshness assessment of one contract."""

    contract_eligibility: ContractEligibilityResult
    quote_quality: QuoteQualityResult

    @property
    def contract_symbol(self) -> str:
        return self.contract_eligibility.contract_symbol

    @property
    def eligible(self) -> bool:
        return (
            self.contract_eligibility.eligible
            and self.quote_quality.eligible
        )


@dataclass(frozen=True)
class PreparedOpportunityInput:
    """Validated analytical input and quality diagnostics."""

    chain: OptionChain

    chain_quality: ChainQualityResult

    quality_config: MarketDataQualityConfig

    original_contract_count: int

    contract_assessments: tuple[
        OpportunityContractAssessment, ...
    ]

    ingestion_report: OptionChainIngestionReport | None = None

    @property
    def eligible_contract_count(self) -> int:
        return sum(
            assessment.eligible
            for assessment in self.contract_assessments
        )

    @property
    def rejected_contract_count(self) -> int:
        return (
            self.original_contract_count
            - self.eligible_contract_count
        )


def prepare_opportunity_input(
    chain: OptionChain,
    *,
    evaluated_at: datetime,
    config: MarketDataQualityConfig = (
        MarketDataQualityConfig()
    ),
) -> PreparedOpportunityInput:
    """Validate a snapshot before quantitative spread analysis.

    Chain-level quality failures prevent discovery entirely.

    Individual incompatible or stale contracts are excluded
    without invalidating an otherwise acceptable snapshot.

    The original provider snapshot is not modified.
    """

    chain_quality = evaluate_chain_quality(
        chain,
        evaluated_at=evaluated_at,
        config=config,
    )

    if not chain_quality.eligible:
        raise OpportunityMarketDataQualityError(
            chain_quality
        )

    selected_price = chain_quality.selected_price

    if selected_price is None:
        raise RuntimeError(
            "Eligible chain has no selected underlying price."
        )

    assessments = []
    eligible_quotes = []

    for quote in chain.contracts:
        contract_eligibility = (
            evaluate_contract_eligibility(
                quote.contract
            )
        )

        quote_quality = evaluate_quote_quality(
            quote,
            evaluated_at=chain_quality.evaluated_at,
            config=config,
        )

        assessment = OpportunityContractAssessment(
            contract_eligibility=contract_eligibility,
            quote_quality=quote_quality,
        )

        assessments.append(assessment)

        if assessment.eligible:
            eligible_quotes.append(quote)

    analytical_chain = OptionChain(
        underlying_symbol=chain.underlying_symbol,
        underlying_price=selected_price,
        as_of=chain.as_of,
        contracts=eligible_quotes,
        metadata=chain.metadata,
        underlying_observations=(
            chain.underlying_observations
        ),
    )

    return PreparedOpportunityInput(
        chain=analytical_chain,
        chain_quality=chain_quality,
        quality_config=config,
        original_contract_count=len(chain.contracts),
        contract_assessments=tuple(assessments),
        ingestion_report=chain.ingestion_report,
    )
