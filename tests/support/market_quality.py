"""Synthetic market-data quality helpers for regression tests."""

from datetime import datetime

from app.data.chain_metadata import OptionChainMetadata
from app.data.contract_metadata import (
    DeliverableAssetType,
    ExerciseStyle,
    OptionContractMetadata,
    OptionDeliverable,
    SettlementType,
)
from app.data.underlying_price import (
    UnderlyingPriceBasis,
    UnderlyingPriceObservation,
)


def standard_contract_metadata(
    symbol: str,
) -> OptionContractMetadata:
    """Construct standard synthetic equity option metadata."""

    return OptionContractMetadata(
        non_standard=False,
        mini=False,
        exercise_style=ExerciseStyle.AMERICAN,
        settlement_type=SettlementType.PHYSICAL,
        option_root=symbol,
        deliverables=(
            OptionDeliverable(
                symbol=symbol,
                asset_type=DeliverableAssetType.EQUITY,
                units=100,
            ),
        ),
    )


def valid_chain_metadata() -> OptionChainMetadata:
    """Construct complete synthetic chain quality metadata."""

    return OptionChainMetadata(
        is_delayed=False,
        is_truncated=False,
        underlying_is_delayed=False,
    )


def valid_underlying_observations(
    symbol: str,
    price: float,
    observed_at: datetime,
) -> tuple[UnderlyingPriceObservation, ...]:
    """Construct an explicitly timestamped synthetic trade."""

    return (
        UnderlyingPriceObservation(
            symbol=symbol,
            price=price,
            observed_at=observed_at,
            basis=UnderlyingPriceBasis.LAST_TRADE,
            source="test",
            is_delayed=False,
        ),
    )
