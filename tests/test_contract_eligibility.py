"""Regression tests for deterministic contract eligibility."""

from dataclasses import FrozenInstanceError
from datetime import date

import pytest

from app.data.contract_eligibility import (
    ContractEligibilityResult,
    ContractRejectionReason,
    evaluate_contract_eligibility,
)
from app.data.contract_metadata import (
    DeliverableAssetType,
    ExerciseStyle,
    OptionContractMetadata,
    OptionDeliverable,
    SettlementType,
)
from app.data.options import OptionContract


Reason = ContractRejectionReason

EXPIRATION = date(2027, 1, 8)


def make_deliverable(symbol="SPY", **overrides):
    values = {
        "symbol": symbol,
        "asset_type": DeliverableAssetType.EQUITY,
        "units": 100.0,
        "currency": None,
    }

    values.update(overrides)

    return OptionDeliverable(**values)


def make_metadata(symbol="SPY", **overrides):
    values = {
        "non_standard": False,
        "mini": False,
        "exercise_style": ExerciseStyle.AMERICAN,
        "settlement_type": SettlementType.PHYSICAL,
        "option_root": symbol,
        "deliverables": (
            make_deliverable(symbol),
        ),
    }

    values.update(overrides)

    return OptionContractMetadata(**values)


def make_contract(symbol="SPY", **overrides):
    values = {
        "underlying_symbol": symbol,
        "contract_symbol": (
            f"{symbol}   270108C00719000"
        ),
        "option_type": "call",
        "strike": 719.0,
        "expiration": EXPIRATION,
        "multiplier": 100,
        "metadata": make_metadata(symbol),
    }

    values.update(overrides)

    return OptionContract(**values)


def assert_rejected(contract, *expected_reasons):
    result = evaluate_contract_eligibility(
        contract
    )

    assert result.eligible is False

    assert result.reasons == tuple(
        expected_reasons
    )

    assert (
        result.contract_symbol
        == contract.contract_symbol
    )

    return result


# ============================================================
# Supported contracts
# ============================================================


@pytest.mark.parametrize(
    "symbol",
    [
        "SPY",
        "QQQ",
        "IWM",
        "AAPL",
        "MSFT",
        "NVDA",
    ],
)
@pytest.mark.parametrize(
    "option_type",
    ["call", "put"],
)
def test_standard_contract_eligible(
    symbol,
    option_type,
):
    right = "C" if option_type == "call" else "P"

    contract = make_contract(
        symbol,
        option_type=option_type,
        contract_symbol=(
            f"{symbol}   270108{right}00719000"
        ),
    )

    result = evaluate_contract_eligibility(
        contract
    )

    assert isinstance(
        result,
        ContractEligibilityResult,
    )

    assert result.eligible is True
    assert result.reasons == ()

    assert (
        result.contract_symbol
        == contract.contract_symbol
    )


def test_normalized_symbols_eligible():
    contract = make_contract(
        " spy ",
        metadata=make_metadata(" spy "),
    )

    result = evaluate_contract_eligibility(
        contract
    )

    assert result.eligible is True


# ============================================================
# Standard and mini classification
# ============================================================


@pytest.mark.parametrize(
    "field, value, expected_reason",
    [
        (
            "non_standard",
            True,
            Reason.NON_STANDARD,
        ),
        (
            "non_standard",
            None,
            Reason.NON_STANDARD_UNKNOWN,
        ),
        (
            "mini",
            True,
            Reason.MINI,
        ),
        (
            "mini",
            None,
            Reason.MINI_UNKNOWN,
        ),
    ],
)
def test_contract_classification_rejected(
    field,
    value,
    expected_reason,
):
    metadata = make_metadata(
        **{field: value}
    )

    contract = make_contract(
        metadata=metadata,
    )

    assert_rejected(
        contract,
        expected_reason,
    )


# ============================================================
# Contract multiplier
# ============================================================


@pytest.mark.parametrize(
    "multiplier",
    [1, 10, 50, 99, 101, 150, 1000],
)
def test_unsupported_multiplier_rejected(
    multiplier,
):
    contract = make_contract(
        multiplier=multiplier,
    )

    assert_rejected(
        contract,
        Reason.UNSUPPORTED_MULTIPLIER,
    )


# ============================================================
# Exercise and settlement
# ============================================================


@pytest.mark.parametrize(
    "value, expected_reason",
    [
        (
            None,
            Reason.EXERCISE_STYLE_UNKNOWN,
        ),
        (
            ExerciseStyle.EUROPEAN,
            Reason.UNSUPPORTED_EXERCISE_STYLE,
        ),
    ],
)
def test_unsupported_exercise_style(
    value,
    expected_reason,
):
    contract = make_contract(
        metadata=make_metadata(
            exercise_style=value,
        ),
    )

    assert_rejected(
        contract,
        expected_reason,
    )


@pytest.mark.parametrize(
    "value, expected_reason",
    [
        (
            None,
            Reason.SETTLEMENT_TYPE_UNKNOWN,
        ),
        (
            SettlementType.CASH,
            Reason.UNSUPPORTED_SETTLEMENT_TYPE,
        ),
    ],
)
def test_unsupported_settlement_type(
    value,
    expected_reason,
):
    contract = make_contract(
        metadata=make_metadata(
            settlement_type=value,
        ),
    )

    assert_rejected(
        contract,
        expected_reason,
    )


# ============================================================
# Option root compatibility
# ============================================================


def test_unknown_option_root_rejected():
    contract = make_contract(
        metadata=make_metadata(
            option_root=None,
        ),
    )

    assert_rejected(
        contract,
        Reason.OPTION_ROOT_UNKNOWN,
    )


@pytest.mark.parametrize(
    "root",
    ["SPY1", "SPY2", "QQQ", "SPX"],
)
def test_mismatched_option_root_rejected(root):
    contract = make_contract(
        metadata=make_metadata(
            option_root=root,
        ),
    )

    assert_rejected(
        contract,
        Reason.OPTION_ROOT_MISMATCH,
    )


# ============================================================
# Deliverable collection
# ============================================================


def test_unknown_deliverables_rejected():
    contract = make_contract(
        metadata=make_metadata(
            deliverables=None,
        ),
    )

    assert_rejected(
        contract,
        Reason.DELIVERABLES_UNKNOWN,
    )


def test_empty_deliverables_rejected():
    contract = make_contract(
        metadata=make_metadata(
            deliverables=(),
        ),
    )

    assert_rejected(
        contract,
        Reason.UNSUPPORTED_DELIVERABLE_COUNT,
    )


def test_multiple_equity_deliverables_rejected():
    contract = make_contract(
        metadata=make_metadata(
            deliverables=(
                make_deliverable(),
                make_deliverable("QQQ"),
            ),
        ),
    )

    assert_rejected(
        contract,
        Reason.UNSUPPORTED_DELIVERABLE_COUNT,
    )


def test_equity_and_cash_deliverables_rejected():
    contract = make_contract(
        metadata=make_metadata(
            deliverables=(
                make_deliverable(),
                make_deliverable(
                    "USD",
                    asset_type=DeliverableAssetType.CASH,
                    units=25.0,
                    currency="USD",
                ),
            ),
        ),
    )

    assert_rejected(
        contract,
        Reason.UNSUPPORTED_DELIVERABLE_COUNT,
    )


def test_split_equity_deliverables_rejected():
    contract = make_contract(
        metadata=make_metadata(
            deliverables=(
                make_deliverable(units=50.0),
                make_deliverable(units=50.0),
            ),
        ),
    )

    assert_rejected(
        contract,
        Reason.UNSUPPORTED_DELIVERABLE_COUNT,
    )


# ============================================================
# Individual deliverable compatibility
# ============================================================


@pytest.mark.parametrize(
    "asset_type",
    [
        DeliverableAssetType.CASH,
        DeliverableAssetType.OTHER,
    ],
)
def test_unsupported_deliverable_asset(
    asset_type,
):
    contract = make_contract(
        metadata=make_metadata(
            deliverables=(
                make_deliverable(
                    asset_type=asset_type,
                ),
            ),
        ),
    )

    assert_rejected(
        contract,
        Reason.UNSUPPORTED_DELIVERABLE_ASSET,
    )


@pytest.mark.parametrize(
    "symbol",
    ["QQQ", "SPY1", "USD"],
)
def test_deliverable_symbol_mismatch(symbol):
    contract = make_contract(
        metadata=make_metadata(
            deliverables=(
                make_deliverable(symbol),
            ),
        ),
    )

    assert_rejected(
        contract,
        Reason.DELIVERABLE_SYMBOL_MISMATCH,
    )


@pytest.mark.parametrize(
    "units",
    [0.5, 1.0, 10.0, 50.0, 99.99, 100.01, 150.0],
)
def test_unsupported_deliverable_units(units):
    contract = make_contract(
        metadata=make_metadata(
            deliverables=(
                make_deliverable(units=units),
            ),
        ),
    )

    assert_rejected(
        contract,
        Reason.UNSUPPORTED_DELIVERABLE_UNITS,
    )


@pytest.mark.parametrize(
    "currency",
    ["USD", "EUR", "JPY"],
)
def test_unsupported_deliverable_currency(
    currency,
):
    contract = make_contract(
        metadata=make_metadata(
            deliverables=(
                make_deliverable(
                    currency=currency,
                ),
            ),
        ),
    )

    assert_rejected(
        contract,
        Reason.UNSUPPORTED_DELIVERABLE_CURRENCY,
    )


# ============================================================
# Unknown compatibility metadata
# ============================================================


def test_entirely_unknown_metadata_rejected():
    contract = make_contract(
        metadata=OptionContractMetadata(),
    )

    assert_rejected(
        contract,
        Reason.NON_STANDARD_UNKNOWN,
        Reason.MINI_UNKNOWN,
        Reason.EXERCISE_STYLE_UNKNOWN,
        Reason.SETTLEMENT_TYPE_UNKNOWN,
        Reason.OPTION_ROOT_UNKNOWN,
        Reason.DELIVERABLES_UNKNOWN,
    )


def test_legacy_contract_constructor_rejected():
    contract = OptionContract(
        underlying_symbol="SPY",
        contract_symbol="SPY   270108C00719000",
        option_type="call",
        strike=719.0,
        expiration=EXPIRATION,
        multiplier=100,
    )

    result = evaluate_contract_eligibility(
        contract
    )

    assert result.eligible is False
    assert len(result.reasons) == 6


def test_partial_metadata_rejected():
    contract = make_contract(
        metadata=OptionContractMetadata(
            non_standard=False,
            mini=False,
        ),
    )

    assert_rejected(
        contract,
        Reason.EXERCISE_STYLE_UNKNOWN,
        Reason.SETTLEMENT_TYPE_UNKNOWN,
        Reason.OPTION_ROOT_UNKNOWN,
        Reason.DELIVERABLES_UNKNOWN,
    )


# ============================================================
# Combined rejection reasons
# ============================================================


def test_adjusted_contract_rejected():
    contract = make_contract(
        metadata=make_metadata(
            non_standard=True,
            option_root="SPY1",
            deliverables=(
                make_deliverable(units=150.0),
            ),
        ),
    )

    assert_rejected(
        contract,
        Reason.NON_STANDARD,
        Reason.OPTION_ROOT_MISMATCH,
        Reason.UNSUPPORTED_DELIVERABLE_UNITS,
    )


def test_mini_contract_rejected():
    contract = make_contract(
        multiplier=10,
        metadata=make_metadata(
            mini=True,
            deliverables=(
                make_deliverable(units=10.0),
            ),
        ),
    )

    assert_rejected(
        contract,
        Reason.MINI,
        Reason.UNSUPPORTED_MULTIPLIER,
        Reason.UNSUPPORTED_DELIVERABLE_UNITS,
    )


def test_european_cash_settled_contract_rejected():
    contract = make_contract(
        metadata=make_metadata(
            exercise_style=ExerciseStyle.EUROPEAN,
            settlement_type=SettlementType.CASH,
        ),
    )

    assert_rejected(
        contract,
        Reason.UNSUPPORTED_EXERCISE_STYLE,
        Reason.UNSUPPORTED_SETTLEMENT_TYPE,
    )


def test_multiple_deliverable_reasons_preserved():
    contract = make_contract(
        metadata=make_metadata(
            deliverables=(
                make_deliverable(
                    "USD",
                    asset_type=DeliverableAssetType.CASH,
                    units=25.0,
                    currency="USD",
                ),
            ),
        ),
    )

    assert_rejected(
        contract,
        Reason.UNSUPPORTED_DELIVERABLE_ASSET,
        Reason.DELIVERABLE_SYMBOL_MISMATCH,
        Reason.UNSUPPORTED_DELIVERABLE_UNITS,
        Reason.UNSUPPORTED_DELIVERABLE_CURRENCY,
    )


def test_all_independent_reasons_preserved():
    contract = make_contract(
        multiplier=10,
        metadata=make_metadata(
            non_standard=True,
            mini=True,
            exercise_style=ExerciseStyle.EUROPEAN,
            settlement_type=SettlementType.CASH,
            option_root="SPY1",
            deliverables=(
                make_deliverable(
                    "USD",
                    asset_type=DeliverableAssetType.CASH,
                    units=25.0,
                    currency="USD",
                ),
            ),
        ),
    )

    assert_rejected(
        contract,
        Reason.NON_STANDARD,
        Reason.MINI,
        Reason.UNSUPPORTED_MULTIPLIER,
        Reason.UNSUPPORTED_EXERCISE_STYLE,
        Reason.UNSUPPORTED_SETTLEMENT_TYPE,
        Reason.OPTION_ROOT_MISMATCH,
        Reason.UNSUPPORTED_DELIVERABLE_ASSET,
        Reason.DELIVERABLE_SYMBOL_MISMATCH,
        Reason.UNSUPPORTED_DELIVERABLE_UNITS,
        Reason.UNSUPPORTED_DELIVERABLE_CURRENCY,
    )


# ============================================================
# Determinism and result integrity
# ============================================================


def test_repeated_evaluation_is_deterministic():
    contract = make_contract(
        metadata=OptionContractMetadata(),
    )

    first = evaluate_contract_eligibility(
        contract
    )

    for _ in range(10):
        assert (
            evaluate_contract_eligibility(contract)
            == first
        )


def test_evaluation_does_not_modify_contract():
    contract = make_contract()

    original = contract.model_dump()

    evaluate_contract_eligibility(contract)

    assert contract.model_dump() == original


def test_reasons_are_immutable_tuple():
    contract = make_contract(
        metadata=OptionContractMetadata(),
    )

    result = evaluate_contract_eligibility(
        contract
    )

    assert isinstance(result.reasons, tuple)

    assert all(
        isinstance(reason, ContractRejectionReason)
        for reason in result.reasons
    )


def test_result_is_immutable():
    result = evaluate_contract_eligibility(
        make_contract()
    )

    with pytest.raises(FrozenInstanceError):
        result.reasons = (
            Reason.NON_STANDARD,
        )


def test_rejection_reasons_are_unique():
    result = evaluate_contract_eligibility(
        make_contract(
            metadata=OptionContractMetadata(),
        )
    )

    assert len(result.reasons) == len(
        set(result.reasons)
    )


def test_rejection_reason_values_are_unique():
    values = [
        reason.value
        for reason in ContractRejectionReason.__members__.values()
    ]

    assert len(values) == len(set(values))


def test_rejection_reasons_are_machine_readable():
    result = evaluate_contract_eligibility(
        make_contract(
            metadata=make_metadata(
                settlement_type=SettlementType.CASH,
            ),
        )
    )

    assert tuple(
        reason.value
        for reason in result.reasons
    ) == (
        "unsupported_settlement_type",
    )


@pytest.mark.parametrize(
    "value",
    [None, {}, [], "SPY", 100, True],
)
def test_invalid_contract_input_rejected(value):
    with pytest.raises(
        TypeError,
        match="OptionContract",
    ):
        evaluate_contract_eligibility(value)


def test_contract_json_round_trip_preserves_eligibility():
    contract = make_contract()

    restored = OptionContract.model_validate_json(
        contract.model_dump_json()
    )

    assert (
        evaluate_contract_eligibility(restored)
        == evaluate_contract_eligibility(contract)
    )
