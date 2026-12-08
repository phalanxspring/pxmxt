"""Normalize Schwab-specific option contract metadata."""

from datetime import datetime, timezone
from math import isfinite

from app.data.chain_metadata import OptionChainMetadata
from typing import Any

from app.data.contract_metadata import (
    DeliverableAssetType,
    ExerciseStyle,
    OptionContractMetadata,
    OptionDeliverable,
    SettlementType,
)


_EXERCISE_STYLES = {
    "A": ExerciseStyle.AMERICAN,
    "E": ExerciseStyle.EUROPEAN,
}


_SETTLEMENT_TYPES = {
    "P": SettlementType.PHYSICAL,
    "C": SettlementType.CASH,
}


_ASSET_TYPES = {
    "STOCK": DeliverableAssetType.EQUITY,
    "CASH": DeliverableAssetType.CASH,
}


def _optional_boolean(value: Any) -> bool | None:
    """Preserve actual booleans without coercion."""

    return value if isinstance(value, bool) else None


def _optional_text(value: Any) -> str | None:
    """Normalize nonempty textual metadata."""

    if not isinstance(value, str):
        return None

    value = value.strip().upper()

    return value or None


def _positive_units(value: Any) -> float | None:
    """Validate deliverable quantities without coercion."""

    if isinstance(value, bool):
        return None

    if not isinstance(value, (int, float)):
        return None

    try:
        units = float(value)
    except (ValueError, OverflowError):
        return None

    if not isfinite(units) or units <= 0:
        return None

    return units


def _normalize_deliverables(
    value: Any,
) -> tuple[OptionDeliverable, ...] | None:
    """Normalize a complete deliverable collection.

    If any component cannot be interpreted safely,
    the entire collection remains unknown.

    Never discard individual components from an
    adjusted contract's deliverable.
    """

    if not isinstance(value, list):
        return None

    deliverables = []

    for entry in value:
        if not isinstance(entry, dict):
            return None

        symbol = _optional_text(
            entry.get("symbol")
        )

        raw_asset_type = _optional_text(
            entry.get("assetType")
        )

        units = _positive_units(
            entry.get("deliverableUnits")
        )

        raw_currency = entry.get("currencyType")

        currency = _optional_text(raw_currency)

        if raw_currency is not None and currency is None:
            return None

        if (
            symbol is None
            or raw_asset_type is None
            or units is None
        ):
            return None

        asset_type = _ASSET_TYPES.get(
            raw_asset_type,
            DeliverableAssetType.OTHER,
        )

        deliverables.append(
            OptionDeliverable(
                symbol=symbol,
                asset_type=asset_type,
                units=units,
                currency=currency,
            )
        )

    return tuple(deliverables)


def normalize_contract_metadata(
    entry: dict[str, Any],
) -> OptionContractMetadata:
    """Translate Schwab option contract characteristics."""

    if not isinstance(entry, dict):
        raise ValueError(
            "Schwab contract metadata must be a dictionary."
        )

    exercise_code = _optional_text(
        entry.get("exerciseType")
    )

    settlement_code = _optional_text(
        entry.get("settlementType")
    )

    return OptionContractMetadata(
        non_standard=_optional_boolean(
            entry.get("nonStandard")
        ),
        mini=_optional_boolean(
            entry.get("mini")
        ),
        exercise_style=_EXERCISE_STYLES.get(
            exercise_code
        ),
        settlement_type=_SETTLEMENT_TYPES.get(
            settlement_code
        ),
        option_root=_optional_text(
            entry.get("optionRoot")
        ),
        deliverables=_normalize_deliverables(
            entry.get("optionDeliverablesList")
        ),
    )


def _optional_timestamp(
    value: Any,
) -> datetime | None:
    """Normalize a Schwab millisecond Unix timestamp.

    Missing, malformed, nonfinite, nonpositive and
    out-of-range timestamps remain unknown.
    """

    if isinstance(value, bool):
        return None

    if not isinstance(value, (int, float)):
        return None

    try:
        milliseconds = float(value)

        if (
            not isfinite(milliseconds)
            or milliseconds <= 0
            or not milliseconds.is_integer()
        ):
            return None

        return datetime.fromtimestamp(
            milliseconds / 1000,
            tz=timezone.utc,
        )

    except (
        ValueError,
        OverflowError,
        OSError,
    ):
        return None


def normalize_chain_metadata(
    payload: dict[str, Any],
) -> OptionChainMetadata:
    """Translate Schwab option-chain quality metadata."""

    if not isinstance(payload, dict):
        raise ValueError(
            "Schwab chain metadata must be a dictionary."
        )

    underlying = payload.get("underlying")

    if not isinstance(underlying, dict):
        underlying = {}

    return OptionChainMetadata(
        is_delayed=_optional_boolean(
            payload.get("isDelayed")
        ),
        is_truncated=_optional_boolean(
            payload.get("isChainTruncated")
        ),
        underlying_is_delayed=_optional_boolean(
            underlying.get("delayed")
        ),
        underlying_quote_timestamp=_optional_timestamp(
            underlying.get("quoteTime")
        ),
    )
