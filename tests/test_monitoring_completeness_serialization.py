"""Public-state serialization regression."""

from dataclasses import asdict, fields
from datetime import datetime, timezone
import json

import pytest

from app.monitoring.completeness import (
    AlertEvaluationEvidence,
    EvaluationState,
    MonitoringCompleteness,
)
from app.monitoring.models import AlertCategory


NOW = datetime(
    2026, 12, 11, 20, 30,
    tzinfo=timezone.utc,
)

SCOPES = (
    ("", ""),
    ("SPY", ""),
    ("SPY", "P001"),
    ("QQQ", " P001 "),
)


def test_only_public_dataclass_fields():
    assert tuple(
        item.name
        for item in fields(MonitoringCompleteness)
    ) == ("evaluated_at", "evidence")


def test_empty_completeness_asdict():
    result = MonitoringCompleteness(NOW)

    assert asdict(result) == {
        "evaluated_at": NOW,
        "evidence": (),
    }


@pytest.mark.parametrize(
    "category",
    tuple(AlertCategory),
)
@pytest.mark.parametrize(
    "state",
    tuple(EvaluationState),
)
@pytest.mark.parametrize("scope", SCOPES)
def test_public_serialization(category, state, scope):
    key = (
        category.value,
        "Example metric",
        *scope,
    )

    diagnostic = (
        "Evaluation unavailable."
        if state is EvaluationState.UNAVAILABLE
        else None
    )

    item = AlertEvaluationEvidence(
        key, state, diagnostic
    )

    result = MonitoringCompleteness(
        NOW, (item,)
    )

    serialized = asdict(result)

    assert set(serialized) == {
        "evaluated_at", "evidence"
    }

    assert serialized["evaluated_at"] == NOW

    assert serialized["evidence"] == (
        {
            "alert_key": key,
            "state": state,
            "diagnostic": diagnostic,
            "condition_cleared": False,
        },
    )

    assert result.evidence_for(key) is item

    restored = MonitoringCompleteness(
        serialized["evaluated_at"],
        tuple(
            AlertEvaluationEvidence(**entry)
            for entry in serialized["evidence"]
        ),
    )

    assert restored == result
    assert hash(restored) == hash(result)
    assert restored.evidence_for(key) == item


def test_mixed_evidence_serialization():
    evidence = tuple(
        AlertEvaluationEvidence(
            (
                "greek_exposure",
                "Gross gamma",
                "SPY",
                f"P{number}",
            ),
            state,
            "Unavailable"
            if state is EvaluationState.UNAVAILABLE
            else None,
        )
        for number, state in enumerate(EvaluationState)
    )

    result = MonitoringCompleteness(NOW, evidence)
    serialized = asdict(result)

    assert len(serialized["evidence"]) == 3
    assert "_index" not in serialized

    for original, exported in zip(
        evidence, serialized["evidence"]
    ):
        assert exported["alert_key"] == original.alert_key
        assert exported["state"] == original.state
        assert exported["diagnostic"] == original.diagnostic


def test_explicit_json_timestamp_conversion():
    key = (
        "expiration",
        "Expiration proximity",
        "SPY",
        "P001",
    )

    result = MonitoringCompleteness(
        NOW,
        (
            AlertEvaluationEvidence(
                key,
                EvaluationState.EVALUATED,
            ),
        ),
    )

    payload = asdict(result)

    payload["evaluated_at"] = (
        result.evaluated_at.isoformat()
    )

    decoded = json.loads(json.dumps(payload))

    assert decoded["evaluated_at"] == NOW.isoformat()
    assert decoded["evidence"][0]["alert_key"] == list(key)
    assert decoded["evidence"][0]["state"] == "evaluated"
    assert "_index" not in decoded
