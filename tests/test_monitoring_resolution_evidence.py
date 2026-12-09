"""Explicit alert-clearance and snapshot regression."""

from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from itertools import product
from copy import deepcopy
import pickle

import pytest

from app.monitoring.completeness import (
    AlertEvaluationEvidence,
    EvaluationState,
    MonitoringCompleteness,
)
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


NOW = datetime(
    2026, 12, 11, 20, 30,
    tzinfo=timezone.utc,
)

KEY = (
    "greek_exposure",
    "Gross gamma",
    "SPY",
    "P001",
)

SCOPES = (
    ("", ""),
    ("SPY", ""),
    ("QQQ", ""),
    ("SPY", "P001"),
    ("SPY", "P002"),
    ("SPY", " P001 "),
    ("SPY", "p001"),
)

STATES = tuple(EvaluationState)


def make_snapshot(
    completeness=None,
    alerts=(),
    instant=NOW,
):
    return PortfolioMonitoringResult(
        evaluated_at=instant,
        alert_count=len(alerts),
        critical_count=sum(
            item.severity is AlertSeverity.CRITICAL
            for item in alerts
        ),
        warning_count=sum(
            item.severity is AlertSeverity.WARNING
            for item in alerts
        ),
        info_count=sum(
            item.severity is AlertSeverity.INFO
            for item in alerts
        ),
        alerts=alerts,
        completeness=completeness,
    )


def make_alert(key=KEY):
    category, metric, symbol, position = key

    return PortfolioAlert(
        alert_id="A001",
        category=AlertCategory(category),
        severity=AlertSeverity.CRITICAL,
        metric=metric,
        message="Risk condition remains active.",
        observed_value=120.0,
        threshold_value=100.0,
        underlying_symbol=symbol or None,
        position_id=position or None,
        created_at=NOW,
    )


def make_clearance(key=KEY):
    return AlertEvaluationEvidence(
        key,
        EvaluationState.EVALUATED,
        "Condition clearance verified.",
        condition_cleared=True,
    )


@pytest.mark.parametrize(
    "state,cleared,diagnostic",
    tuple(
        product(
            STATES,
            (False, True),
            (None, "Evaluation evidence."),
        )
    ),
)
def test_resolution_state_matrix(
    state, cleared, diagnostic
):
    valid = (
        (
            state is not EvaluationState.UNAVAILABLE
            or diagnostic is not None
        )
        and (
            not cleared
            or (
                state is EvaluationState.EVALUATED
                and diagnostic is not None
            )
        )
    )

    if not valid:
        with pytest.raises(ValueError):
            AlertEvaluationEvidence(
                KEY,
                state,
                diagnostic,
                condition_cleared=cleared,
            )
        return

    evidence = AlertEvaluationEvidence(
        KEY,
        state,
        diagnostic,
        condition_cleared=cleared,
    )

    result = MonitoringCompleteness(
        NOW, (evidence,)
    )

    assert result.can_resolve(KEY) is cleared
    assert result.cleared_count == int(cleared)


@pytest.mark.parametrize(
    "value",
    (None, 0, 1, 0.0, 1.0, "true", "", [], {}),
)
def test_clearance_requires_boolean(value):
    with pytest.raises(TypeError):
        AlertEvaluationEvidence(
            KEY,
            EvaluationState.EVALUATED,
            "Evaluation completed.",
            condition_cleared=value,
        )


@pytest.mark.parametrize(
    "diagnostic",
    ("", " ", chr(9), chr(10), 1, False),
)
def test_clearance_requires_valid_diagnostic(
    diagnostic,
):
    with pytest.raises(ValueError):
        AlertEvaluationEvidence(
            KEY,
            EvaluationState.EVALUATED,
            diagnostic,
            condition_cleared=True,
        )


@pytest.mark.parametrize(
    "category",
    tuple(AlertCategory),
)
@pytest.mark.parametrize("scope", SCOPES)
def test_clearance_identity_isolation(
    category, scope
):
    key = (
        category.value,
        "Example metric",
        *scope,
    )

    result = MonitoringCompleteness(
        NOW, (make_clearance(key),)
    )

    assert result.can_resolve(key)
    assert result.cleared_count == 1

    for other_scope in SCOPES:
        other_key = (
            category.value,
            "Example metric",
            *other_scope,
        )

        assert result.can_resolve(other_key) is (
            other_key == key
        )

    for other_category in AlertCategory:
        other_key = (
            other_category.value,
            "Example metric",
            *scope,
        )

        assert result.can_resolve(other_key) is (
            other_key == key
        )

    assert not result.can_resolve(
        (category.value, "Other metric", *scope)
    )


@pytest.mark.parametrize(
    "metric",
    (
        "Expiration proximity",
        "Expiration reconciliation required",
        "Expiration timing unavailable",
    ),
)
@pytest.mark.parametrize("state", STATES)
def test_expiration_evaluation_not_clearance(
    metric, state
):
    key = (
        "expiration", metric, "SPY", "P001"
    )

    item = AlertEvaluationEvidence(
        key,
        state,
        "Evaluation evidence.",
    )

    result = MonitoringCompleteness(
        NOW, (item,)
    )

    assert not result.can_resolve(key)


def test_missing_evidence_never_authorizes_clearance():
    result = MonitoringCompleteness(NOW)

    assert not result.can_resolve(KEY)
    assert result.cleared_count == 0


def test_successful_evaluation_defaults_to_no_clearance():
    item = AlertEvaluationEvidence(
        KEY,
        EvaluationState.EVALUATED,
    )

    result = MonitoringCompleteness(
        NOW, (item,)
    )

    assert result.was_evaluated(KEY)
    assert not result.can_resolve(KEY)


def test_legacy_snapshot_preserved():
    result = PortfolioMonitoringResult(
        evaluated_at=NOW,
        alert_count=0,
        critical_count=0,
        warning_count=0,
        info_count=0,
        alerts=(),
    )

    assert result.completeness is None


def test_empty_completeness_distinct_from_legacy():
    legacy = make_snapshot()

    explicit = make_snapshot(
        MonitoringCompleteness(NOW)
    )

    assert legacy.completeness is None
    assert explicit.completeness is not None
    assert not explicit.completeness.can_resolve(KEY)
    assert legacy != explicit


@pytest.mark.parametrize(
    "value",
    (False, True, 1, {}, [], "invalid"),
)
def test_invalid_snapshot_completeness(value):
    with pytest.raises(TypeError):
        make_snapshot(value)


@pytest.mark.parametrize(
    "microseconds",
    (-1000000, -1, 1, 1000000),
)
def test_snapshot_timestamp_mismatch(microseconds):
    evidence = MonitoringCompleteness(
        NOW + timedelta(microseconds=microseconds)
    )

    with pytest.raises(ValueError, match="timestamp"):
        make_snapshot(evidence)


@pytest.mark.parametrize(
    "hours",
    (-10, -5, 0, 5, 9),
)
def test_equivalent_snapshot_timestamp(hours):
    instant = NOW.astimezone(
        timezone(timedelta(hours=hours))
    )

    result = make_snapshot(
        MonitoringCompleteness(NOW),
        instant=instant,
    )

    assert result.completeness.evaluated_at == instant


@pytest.mark.parametrize(
    "category",
    tuple(AlertCategory),
)
@pytest.mark.parametrize("scope", SCOPES)
def test_present_alert_cannot_be_cleared(
    category, scope
):
    key = (
        category.value,
        "Example metric",
        *scope,
    )

    evidence = MonitoringCompleteness(
        NOW, (make_clearance(key),)
    )

    with pytest.raises(
        ValueError,
        match="conflicts with clearance",
    ):
        make_snapshot(
            evidence,
            alerts=(make_alert(key),),
        )


@pytest.mark.parametrize("state", STATES)
def test_present_alert_without_clearance_allowed(state):
    evidence = MonitoringCompleteness(
        NOW,
        (
            AlertEvaluationEvidence(
                KEY,
                state,
                "Evaluation evidence.",
            ),
        ),
    )

    result = make_snapshot(
        evidence,
        alerts=(make_alert(),),
    )

    assert result.alert_count == 1
    assert not result.completeness.can_resolve(KEY)


def test_clearance_for_different_position_allowed():
    other = (
        "greek_exposure",
        "Gross gamma",
        "SPY",
        "P002",
    )

    evidence = MonitoringCompleteness(
        NOW, (make_clearance(other),)
    )

    result = make_snapshot(
        evidence,
        alerts=(make_alert(),),
    )

    assert result.completeness.can_resolve(other)
    assert not result.completeness.can_resolve(KEY)


def test_clearance_survives_public_serialization():
    evidence = MonitoringCompleteness(
        NOW, (make_clearance(),)
    )

    payload = asdict(evidence)

    assert payload["evidence"][0]["condition_cleared"]

    restored = MonitoringCompleteness(
        payload["evaluated_at"],
        tuple(
            AlertEvaluationEvidence(**item)
            for item in payload["evidence"]
        ),
    )

    assert restored == evidence
    assert restored.can_resolve(KEY)


def test_snapshot_public_serialization():
    result = make_snapshot(
        MonitoringCompleteness(
            NOW, (make_clearance(),)
        )
    )

    payload = asdict(result)

    assert payload["completeness"]["evidence"][0][
        "condition_cleared"
    ]

    assert "_index" not in payload["completeness"]


def test_clearance_copy_and_pickle():
    original = make_snapshot(
        MonitoringCompleteness(
            NOW, (make_clearance(),)
        )
    )

    for restored in (
        deepcopy(original),
        pickle.loads(pickle.dumps(original)),
    ):
        assert restored == original
        assert restored.completeness.can_resolve(KEY)


def test_replacement_revalidates_clearance():
    evidence = make_clearance()

    with pytest.raises(ValueError):
        replace(
            evidence,
            state=EvaluationState.UNAVAILABLE,
        )


def test_replacement_can_remove_clearance():
    original = make_clearance()

    updated = replace(
        original,
        condition_cleared=False,
    )

    result = MonitoringCompleteness(
        NOW, (updated,)
    )

    assert not result.can_resolve(KEY)
    assert original.condition_cleared
