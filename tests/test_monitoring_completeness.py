"""Permanent monitoring completeness domain regression."""

from copy import copy, deepcopy
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone, tzinfo
from itertools import product
import pickle
from zoneinfo import ZoneInfo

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

STATES = tuple(EvaluationState)

CATEGORIES = tuple(
    category.value for category in AlertCategory
)

SCOPES = (
    ("", ""),
    ("SPY", ""),
    ("QQQ", ""),
    ("SPY", "P001"),
    ("SPY", "P002"),
    ("QQQ", "P001"),
    ("SPY", "p001"),
    ("SPY", " P001 "),
)

METRICS = (
    "Absolute delta",
    "Absolute gamma",
    "Absolute theta",
    "Absolute vega",
    "Absolute rho",
    "Gross delta",
    "Gross gamma",
    "Gross theta",
    "Gross vega",
    "Gross rho",
)

KEY = (
    "greek_exposure", "Gross gamma", "SPY", "P001"
)


def make_evidence(
    key=KEY,
    state=EvaluationState.EVALUATED,
):
    return AlertEvaluationEvidence(
        key,
        state,
        "Evaluation unavailable."
        if state is EvaluationState.UNAVAILABLE
        else None,
    )


@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("state", STATES)
def test_category_scope_state_matrix(
    category, scope, state
):
    key = (category, "Example metric", *scope)
    evidence = make_evidence(key, state)

    result = MonitoringCompleteness(
        NOW, (evidence,)
    )

    assert result.evidence_for(key) is evidence
    assert result.state_for(key) is state

    expected = state is EvaluationState.EVALUATED

    assert result.was_evaluated(key) is expected
    assert evidence.evaluated is expected

    assert result.evidence_count == 1

    assert result.evaluated_count == int(
        state is EvaluationState.EVALUATED
    )

    assert result.unavailable_count == int(
        state is EvaluationState.UNAVAILABLE
    )

    assert result.not_evaluated_count == int(
        state is EvaluationState.NOT_EVALUATED
    )


@pytest.mark.parametrize("metric", METRICS)
@pytest.mark.parametrize("scope", SCOPES)
def test_exact_greek_identity(metric, scope):
    key = ("greek_exposure", metric, *scope)
    evidence = make_evidence(key)

    result = MonitoringCompleteness(
        NOW, (evidence,)
    )

    assert result.was_evaluated(key)

    for other_scope in SCOPES:
        other_key = (
            "greek_exposure", metric, *other_scope
        )

        if other_key != key:
            assert result.evidence_for(other_key) is None
            assert not result.was_evaluated(other_key)

    for other_metric in METRICS:
        if other_metric != metric:
            assert not result.was_evaluated(
                ("greek_exposure", other_metric, *scope)
            )


@pytest.mark.parametrize("category", CATEGORIES)
def test_category_isolation(category):
    key = (category, "Example metric", "SPY", "P001")

    result = MonitoringCompleteness(
        NOW, (make_evidence(key),)
    )

    for other in CATEGORIES:
        candidate = (
            other, "Example metric", "SPY", "P001"
        )

        assert result.was_evaluated(candidate) is (
            other == category
        )


@pytest.mark.parametrize(
    "states",
    tuple(product(STATES, repeat=3)),
)
def test_mixed_evidence_counts(states):
    keys = (
        ("greek_exposure", "Gross gamma", "", ""),
        ("greek_exposure", "Gross gamma", "SPY", ""),
        KEY,
    )

    evidence = tuple(
        make_evidence(key, state)
        for key, state in zip(keys, states)
    )

    result = MonitoringCompleteness(NOW, evidence)

    assert result.evidence_count == 3

    assert result.evaluated_count == states.count(
        EvaluationState.EVALUATED
    )

    assert result.unavailable_count == states.count(
        EvaluationState.UNAVAILABLE
    )

    assert result.not_evaluated_count == states.count(
        EvaluationState.NOT_EVALUATED
    )

    assert (
        result.evaluated_count
        + result.unavailable_count
        + result.not_evaluated_count
        == result.evidence_count
    )


@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("scope", SCOPES)
def test_missing_evidence_fails_closed(category, scope):
    result = MonitoringCompleteness(NOW)
    key = (category, "Example metric", *scope)

    assert result.evidence_for(key) is None

    assert result.state_for(key) is (
        EvaluationState.NOT_EVALUATED
    )

    assert not result.was_evaluated(key)


def test_explicit_not_evaluated_distinct_from_missing():
    evidence = make_evidence(
        KEY, EvaluationState.NOT_EVALUATED
    )

    result = MonitoringCompleteness(
        NOW, (evidence,)
    )

    missing = (
        "greek_exposure", "Gross gamma", "SPY", "P002"
    )

    assert result.state_for(KEY) is (
        EvaluationState.NOT_EVALUATED
    )

    assert result.state_for(missing) is (
        EvaluationState.NOT_EVALUATED
    )

    assert result.evidence_for(KEY) is evidence
    assert result.evidence_for(missing) is None
    assert result.not_evaluated_count == 1


@pytest.mark.parametrize(
    "first,second",
    tuple(product(STATES, repeat=2)),
)
def test_duplicate_and_conflicting_evidence(first, second):
    with pytest.raises(ValueError, match="Duplicate"):
        MonitoringCompleteness(
            NOW,
            (
                make_evidence(KEY, first),
                make_evidence(KEY, second),
            ),
        )


INVALID_KEYS = (
    None,
    True,
    1,
    "invalid",
    (),
    ("greek_exposure",),
    ("greek_exposure", "Gross gamma", ""),
    ("greek_exposure", "Gross gamma", "", "", ""),
    ["greek_exposure", "Gross gamma", "", ""],
    ("invalid_category", "Gross gamma", "", ""),
    ("", "Gross gamma", "", ""),
    ("greek_exposure", "", "", ""),
    ("greek_exposure", " ", "", ""),
    ("greek_exposure", None, "", ""),
    ("greek_exposure", "Gross gamma", None, ""),
    ("greek_exposure", "Gross gamma", " ", ""),
    ("greek_exposure", "Gross gamma", "", "P001"),
    ("greek_exposure", "Gross gamma", "SPY", " "),
    ("greek_exposure", "Gross gamma", "SPY", None),
    ("greek_exposure", "Gross gamma", "SPY", 123),
)


@pytest.mark.parametrize("key", INVALID_KEYS)
def test_invalid_identity_rejected(key):
    with pytest.raises(ValueError):
        make_evidence(key)


@pytest.mark.parametrize("key", INVALID_KEYS)
@pytest.mark.parametrize(
    "method",
    ("evidence_for", "state_for", "was_evaluated"),
)
def test_invalid_lookup_identity_rejected(key, method):
    result = MonitoringCompleteness(NOW)

    with pytest.raises(ValueError):
        getattr(result, method)(key)


@pytest.mark.parametrize(
    "state",
    (None, True, 1, "evaluated", "unavailable", []),
)
def test_invalid_evaluation_state(state):
    with pytest.raises(TypeError):
        AlertEvaluationEvidence(KEY, state)


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize(
    "diagnostic",
    ("", " ", "\t", 123, False, [], {}),
)
def test_invalid_diagnostic(state, diagnostic):
    with pytest.raises(ValueError):
        AlertEvaluationEvidence(
            KEY, state, diagnostic
        )


def test_unavailable_requires_diagnostic():
    with pytest.raises(ValueError):
        AlertEvaluationEvidence(
            KEY, EvaluationState.UNAVAILABLE
        )


@pytest.mark.parametrize("state", STATES)
def test_diagnostic_preserved_exactly(state):
    diagnostic = "  Evaluation diagnostic.  "

    evidence = AlertEvaluationEvidence(
        KEY, state, diagnostic
    )

    assert evidence.diagnostic == diagnostic


@pytest.mark.parametrize(
    "evidence",
    (None, [], {}, "invalid", 1, True),
)
def test_invalid_evidence_collection(evidence):
    with pytest.raises(TypeError):
        MonitoringCompleteness(NOW, evidence)


@pytest.mark.parametrize(
    "item",
    (None, "invalid", 1, True, {}, ()),
)
def test_invalid_evidence_entry(item):
    with pytest.raises(TypeError):
        MonitoringCompleteness(NOW, (item,))


class MissingOffset(tzinfo):
    def utcoffset(self, dt):
        return None


@pytest.mark.parametrize(
    "instant",
    (
        None,
        True,
        1,
        "2026-12-11",
        NOW.replace(tzinfo=None),
        NOW.replace(tzinfo=MissingOffset()),
    ),
)
def test_invalid_evaluation_timestamp(instant):
    with pytest.raises(ValueError):
        MonitoringCompleteness(instant)


@pytest.mark.parametrize(
    "zone",
    (
        "Pacific/Honolulu",
        "America/New_York",
        "Europe/London",
        "Asia/Tokyo",
        "Australia/Sydney",
        "UTC",
    ),
)
def test_timestamp_normalization(zone):
    instant = NOW.astimezone(ZoneInfo(zone))
    result = MonitoringCompleteness(instant)

    assert result.evaluated_at == NOW
    assert result.evaluated_at.tzinfo is timezone.utc


@pytest.mark.parametrize(
    "microseconds",
    (0, 1, 10, 100, 999999),
)
def test_fractional_timestamp_preservation(microseconds):
    instant = NOW + timedelta(
        microseconds=microseconds
    )

    result = MonitoringCompleteness(instant)

    assert result.evaluated_at == instant


def test_empty_completeness():
    result = MonitoringCompleteness(NOW)

    assert result.evidence == ()
    assert result.evidence_count == 0
    assert result.evaluated_count == 0
    assert result.unavailable_count == 0
    assert result.not_evaluated_count == 0


@pytest.mark.parametrize(
    "attribute,value",
    (
        ("alert_key", ("stress", "Stress loss", "", "")),
        ("state", EvaluationState.UNAVAILABLE),
        ("diagnostic", "Changed"),
    ),
)
def test_evidence_is_frozen(attribute, value):
    evidence = make_evidence()

    with pytest.raises(FrozenInstanceError):
        setattr(evidence, attribute, value)


@pytest.mark.parametrize(
    "attribute,value",
    (
        ("evaluated_at", NOW + timedelta(seconds=1)),
        ("evidence", ()),
        ("_index", {}),
    ),
)
def test_completeness_is_frozen(attribute, value):
    result = MonitoringCompleteness(
        NOW, (make_evidence(),)
    )

    with pytest.raises(FrozenInstanceError):
        setattr(result, attribute, value)


def test_index_is_immutable():
    result = MonitoringCompleteness(
        NOW, (make_evidence(),)
    )

    with pytest.raises(TypeError):
        result._index[KEY] = make_evidence(
            KEY, EvaluationState.NOT_EVALUATED
        )

    assert result.was_evaluated(KEY)


def make_mixed_completeness():
    return MonitoringCompleteness(
        NOW,
        (
            make_evidence(),
            make_evidence(
                (
                    "expiration",
                    "Expiration timing unavailable",
                    "SPY",
                    "P002",
                ),
                EvaluationState.UNAVAILABLE,
            ),
            make_evidence(
                (
                    "greek_exposure",
                    "Gross theta",
                    "QQQ",
                    "P003",
                ),
                EvaluationState.NOT_EVALUATED,
            ),
        ),
    )


def assert_restored(original, restored):
    assert restored == original
    assert hash(restored) == hash(original)
    assert restored.evaluated_at == original.evaluated_at

    for item in original.evidence:
        assert restored.evidence_for(
            item.alert_key
        ) == item

        assert restored.state_for(
            item.alert_key
        ) is item.state


@pytest.mark.parametrize("operation", (copy, deepcopy))
def test_copy_compatibility(operation):
    original = make_mixed_completeness()
    assert_restored(original, operation(original))


@pytest.mark.parametrize(
    "protocol",
    range(pickle.HIGHEST_PROTOCOL + 1),
)
def test_pickle_compatibility(protocol):
    original = make_mixed_completeness()

    restored = pickle.loads(
        pickle.dumps(original, protocol=protocol)
    )

    assert_restored(original, restored)


def test_replacement_rebuilds_index():
    original = make_mixed_completeness()

    replacement = replace(
        original,
        evidence=(),
    )

    assert replacement.evidence_count == 0
    assert not replacement.was_evaluated(KEY)
    assert original.was_evaluated(KEY)
    assert original.evidence_count == 3


def test_replacement_validates_duplicates():
    original = make_mixed_completeness()

    with pytest.raises(ValueError):
        replace(
            original,
            evidence=(
                original.evidence[0],
                original.evidence[0],
            ),
        )


def test_hash_and_dictionary_membership():
    original = make_mixed_completeness()

    indexed = {original: "original"}
    members = {original}

    restored = deepcopy(original)

    assert indexed[restored] == "original"
    assert restored in members


class IterationGuardTuple(tuple):
    blocked = False

    def __iter__(self):
        if self.blocked:
            raise AssertionError(
                "Lookup traversed evidence collection."
            )

        return super().__iter__()


@pytest.mark.parametrize("size", (1, 100, 1000, 10000))
def test_indexed_lookup_without_collection_scan(size):
    evidence = IterationGuardTuple(
        make_evidence(
            (
                "greek_exposure",
                "Gross gamma",
                "SPY",
                f"P{number:05d}",
            )
        )
        for number in range(size)
    )

    result = MonitoringCompleteness(NOW, evidence)

    evidence.blocked = True

    for number in (0, size // 2, size - 1):
        key = (
            "greek_exposure",
            "Gross gamma",
            "SPY",
            f"P{number:05d}",
        )

        assert result.was_evaluated(key)

    missing = (
        "greek_exposure",
        "Gross gamma",
        "SPY",
        "MISSING",
    )

    assert not result.was_evaluated(missing)
