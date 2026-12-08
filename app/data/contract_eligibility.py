"""Deterministic option contract compatibility policy."""

from dataclasses import dataclass
from enum import StrEnum

from app.data.contract_metadata import (
    DeliverableAssetType,
    ExerciseStyle,
    SettlementType,
)
from app.data.options import OptionContract


class ContractRejectionReason(StrEnum):
    """Machine-readable contract rejection reasons."""

    NON_STANDARD_UNKNOWN = "non_standard_unknown"
    NON_STANDARD = "non_standard"

    MINI_UNKNOWN = "mini_unknown"
    MINI = "mini"

    UNSUPPORTED_MULTIPLIER = "unsupported_multiplier"

    EXERCISE_STYLE_UNKNOWN = "exercise_style_unknown"
    UNSUPPORTED_EXERCISE_STYLE = (
        "unsupported_exercise_style"
    )

    SETTLEMENT_TYPE_UNKNOWN = "settlement_type_unknown"
    UNSUPPORTED_SETTLEMENT_TYPE = (
        "unsupported_settlement_type"
    )

    OPTION_ROOT_UNKNOWN = "option_root_unknown"
    OPTION_ROOT_MISMATCH = "option_root_mismatch"

    DELIVERABLES_UNKNOWN = "deliverables_unknown"
    UNSUPPORTED_DELIVERABLE_COUNT = (
        "unsupported_deliverable_count"
    )

    UNSUPPORTED_DELIVERABLE_ASSET = (
        "unsupported_deliverable_asset"
    )

    DELIVERABLE_SYMBOL_MISMATCH = (
        "deliverable_symbol_mismatch"
    )

    UNSUPPORTED_DELIVERABLE_UNITS = (
        "unsupported_deliverable_units"
    )

    UNSUPPORTED_DELIVERABLE_CURRENCY = (
        "unsupported_deliverable_currency"
    )


@dataclass(frozen=True)
class ContractEligibilityResult:
    """Result of evaluating one option contract."""

    contract_symbol: str

    reasons: tuple[ContractRejectionReason, ...]

    @property
    def eligible(self) -> bool:
        return not self.reasons


def evaluate_contract_eligibility(
    contract: OptionContract,
) -> ContractEligibilityResult:
    """Evaluate compatibility with the initial supported universe.

    Missing compatibility information is not treated
    as evidence of a standard contract.

    All independently identifiable rejection reasons
    are retained in deterministic order.
    """

    if not isinstance(contract, OptionContract):
        raise TypeError(
            "contract must be an OptionContract."
        )

    metadata = contract.metadata
    reasons: list[ContractRejectionReason] = []

    reason = ContractRejectionReason

    # Standard contract classification.

    if metadata.non_standard is None:
        reasons.append(reason.NON_STANDARD_UNKNOWN)

    elif metadata.non_standard:
        reasons.append(reason.NON_STANDARD)

    # Mini contract classification.

    if metadata.mini is None:
        reasons.append(reason.MINI_UNKNOWN)

    elif metadata.mini:
        reasons.append(reason.MINI)

    # Contract multiplier.

    if contract.multiplier != 100:
        reasons.append(reason.UNSUPPORTED_MULTIPLIER)

    # Exercise style.

    if metadata.exercise_style is None:
        reasons.append(reason.EXERCISE_STYLE_UNKNOWN)

    elif metadata.exercise_style != ExerciseStyle.AMERICAN:
        reasons.append(
            reason.UNSUPPORTED_EXERCISE_STYLE
        )

    # Settlement mechanism.

    if metadata.settlement_type is None:
        reasons.append(reason.SETTLEMENT_TYPE_UNKNOWN)

    elif metadata.settlement_type != SettlementType.PHYSICAL:
        reasons.append(
            reason.UNSUPPORTED_SETTLEMENT_TYPE
        )

    # Option root compatibility.

    if metadata.option_root is None:
        reasons.append(reason.OPTION_ROOT_UNKNOWN)

    elif metadata.option_root != contract.underlying_symbol:
        reasons.append(reason.OPTION_ROOT_MISMATCH)

    # Exercise deliverable compatibility.

    deliverables = metadata.deliverables

    if deliverables is None:
        reasons.append(reason.DELIVERABLES_UNKNOWN)

    elif len(deliverables) != 1:
        reasons.append(
            reason.UNSUPPORTED_DELIVERABLE_COUNT
        )

    else:
        deliverable = deliverables[0]

        if deliverable.asset_type != DeliverableAssetType.EQUITY:
            reasons.append(
                reason.UNSUPPORTED_DELIVERABLE_ASSET
            )

        if deliverable.symbol != contract.underlying_symbol:
            reasons.append(
                reason.DELIVERABLE_SYMBOL_MISMATCH
            )

        if deliverable.units != 100:
            reasons.append(
                reason.UNSUPPORTED_DELIVERABLE_UNITS
            )

        if deliverable.currency is not None:
            reasons.append(
                reason.UNSUPPORTED_DELIVERABLE_CURRENCY
            )

    return ContractEligibilityResult(
        contract_symbol=contract.contract_symbol,
        reasons=tuple(reasons),
    )
