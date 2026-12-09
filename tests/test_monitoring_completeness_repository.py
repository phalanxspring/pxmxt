"""Persistent monitoring completeness repository regression."""

from datetime import datetime, timedelta, timezone

import pytest

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from app.database.models import (
    MonitoringEvaluationEvidenceRecord,
    MonitoringSnapshotRecord,
)

from app.database.repositories.monitoring import (
    get_latest_monitoring_snapshot,
    get_latest_monitoring_snapshots,
    get_monitoring_snapshot,
    save_monitoring_snapshot,
)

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


T0 = datetime(
    2026, 12, 11, 20, 30,
    tzinfo=timezone.utc,
)

KEY = (
    "greek_exposure",
    "Gross gamma",
    "SPY",
    "P001",
)

MODES = (
    "legacy",
    "empty",
    "populated",
)

SCOPES = (
    ("", ""),
    ("SPY", ""),
    ("QQQ", ""),
    ("SPY", "P001"),
    ("SPY", "P002"),
    ("SPY", "p001"),
    ("SPY", " P001 "),
)

EVIDENCE_STATES = (
    (EvaluationState.EVALUATED, None, False),
    (EvaluationState.EVALUATED, "Evaluated.", False),
    (EvaluationState.EVALUATED, "Cleared.", True),
    (EvaluationState.UNAVAILABLE, "Unavailable.", False),
    (EvaluationState.NOT_EVALUATED, None, False),
    (EvaluationState.NOT_EVALUATED, "Not requested.", False),
)


@pytest.fixture
def isolated_engine(tmp_path):
    database = tmp_path / "completeness.db"

    engine = create_engine(
        f"sqlite:///{database}"
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        cursor = connection.cursor()

        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    MonitoringSnapshotRecord.metadata.create_all(engine)

    try:
        yield engine
    finally:
        engine.dispose()


def make_evidence(
    key=KEY,
    state=EvaluationState.EVALUATED,
    diagnostic="Risk limit passed.",
    cleared=True,
):
    return AlertEvaluationEvidence(
        alert_key=key,
        state=state,
        diagnostic=diagnostic,
        condition_cleared=cleared,
    )


def make_alert(instant, index=0):
    return PortfolioAlert(
        alert_id=f"alert-{instant.isoformat()}-{index}",
        category=AlertCategory.GREEK_EXPOSURE,
        severity=AlertSeverity.CRITICAL,
        metric="Gross theta",
        message="Theta limit breached.",
        observed_value=120.0,
        threshold_value=100.0,
        underlying_symbol="SPY",
        position_id=f"ALERT-{index}",
        created_at=instant,
    )


def make_result(
    instant=T0,
    *,
    mode="populated",
    evidence=None,
    alert_count=0,
):
    if mode == "legacy":
        completeness = None

    elif mode == "empty":
        completeness = MonitoringCompleteness(
            evaluated_at=instant,
        )

    elif mode == "populated":
        completeness = MonitoringCompleteness(
            evaluated_at=instant,
            evidence=(
                (make_evidence(),)
                if evidence is None
                else evidence
            ),
        )

    else:
        raise AssertionError(mode)

    alerts = tuple(
        make_alert(instant, index)
        for index in range(alert_count)
    )

    return PortfolioMonitoringResult(
        evaluated_at=instant,
        alert_count=len(alerts),
        critical_count=len(alerts),
        warning_count=0,
        info_count=0,
        alerts=alerts,
        completeness=completeness,
    )


def persist(engine, *results):
    with Session(engine) as session:
        ids = [
            save_monitoring_snapshot(session, result)
            for result in results
        ]

        session.commit()

    return ids


def evidence_count(session):
    return len(
        session.scalars(
            select(MonitoringEvaluationEvidenceRecord)
        ).all()
    )


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("alert_count", [0, 1, 5])
@pytest.mark.parametrize(
    "retrieval",
    ["by_id", "latest", "history"],
)
def test_snapshot_modes_roundtrip(
    isolated_engine,
    mode,
    alert_count,
    retrieval,
):
    original = make_result(
        mode=mode,
        alert_count=alert_count,
    )

    snapshot_id, = persist(
        isolated_engine,
        original,
    )

    with Session(isolated_engine) as session:
        if retrieval == "by_id":
            restored = get_monitoring_snapshot(
                session,
                snapshot_id,
            )

        elif retrieval == "latest":
            restored_id, restored = (
                get_latest_monitoring_snapshot(session)
            )

            assert restored_id == snapshot_id

        else:
            restored, = get_latest_monitoring_snapshots(
                session,
            )

        assert restored == original

        record = session.get(
            MonitoringSnapshotRecord,
            snapshot_id,
        )

        assert record.has_completeness == (
            mode != "legacy"
        )

        assert evidence_count(session) == (
            1 if mode == "populated" else 0
        )


@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize(
    "state,diagnostic,cleared",
    EVIDENCE_STATES,
)
def test_evidence_states_and_exact_scopes(
    isolated_engine,
    scope,
    state,
    diagnostic,
    cleared,
):
    key = (
        "greek_exposure",
        "Gross gamma",
        *scope,
    )

    evidence = make_evidence(
        key=key,
        state=state,
        diagnostic=diagnostic,
        cleared=cleared,
    )

    original = make_result(
        evidence=(evidence,),
    )

    snapshot_id, = persist(
        isolated_engine,
        original,
    )

    with Session(isolated_engine) as session:
        restored = get_monitoring_snapshot(
            session,
            snapshot_id,
        )

        assert restored == original

        completeness = restored.completeness

        assert completeness.evidence_for(key) == evidence
        assert completeness.state_for(key) == state
        assert completeness.can_resolve(key) == cleared

        record = session.scalars(
            select(MonitoringEvaluationEvidenceRecord)
        ).one()

        assert record.category == key[0]
        assert record.metric == key[1]
        assert record.underlying_symbol == key[2]
        assert record.position_id == key[3]
        assert record.state == state.value
        assert record.diagnostic == diagnostic
        assert record.condition_cleared == cleared


@pytest.mark.parametrize("category", list(AlertCategory))
def test_all_alert_categories_roundtrip(
    isolated_engine,
    category,
):
    key = (
        category.value,
        "Test metric",
        "SPY",
        "P001",
    )

    original = make_result(
        evidence=(make_evidence(key=key),),
    )

    snapshot_id, = persist(
        isolated_engine,
        original,
    )

    with Session(isolated_engine) as session:
        restored = get_monitoring_snapshot(
            session,
            snapshot_id,
        )

        assert restored == original
        assert restored.completeness.can_resolve(key)


@pytest.mark.parametrize("reverse", [False, True])
def test_evidence_order_and_identity_isolation(
    isolated_engine,
    reverse,
):
    evidence = tuple(
        make_evidence(
            key=(
                "greek_exposure",
                "Gross gamma",
                *scope,
            ),
            cleared=index == 3,
        )
        for index, scope in enumerate(SCOPES)
    )

    if reverse:
        evidence = tuple(reversed(evidence))

    original = make_result(
        evidence=evidence,
        alert_count=5,
    )

    snapshot_id, = persist(
        isolated_engine,
        original,
    )

    with Session(isolated_engine) as session:
        restored = get_monitoring_snapshot(
            session,
            snapshot_id,
        )

        assert restored == original
        assert restored.completeness.evidence == evidence

        for item in evidence:
            assert restored.completeness.can_resolve(
                item.alert_key
            ) == item.condition_cleared


@pytest.mark.parametrize("offset", [-10, -5, 0, 5.5, 14])
def test_timestamp_normalization(
    isolated_engine,
    offset,
):
    instant = T0.astimezone(
        timezone(timedelta(hours=offset))
    )

    original = make_result(
        instant,
        alert_count=1,
    )

    snapshot_id, = persist(
        isolated_engine,
        original,
    )

    with Session(isolated_engine) as session:
        restored = get_monitoring_snapshot(
            session,
            snapshot_id,
        )

        assert restored == original

        assert restored.evaluated_at.tzinfo == timezone.utc
        assert restored.completeness.evaluated_at == T0

        assert (
            restored.completeness.evaluated_at.tzinfo
            == timezone.utc
        )

        assert (
            restored.alerts[0].created_at.tzinfo
            == timezone.utc
        )


@pytest.mark.parametrize("limit", [1, 2, 3, 10])
def test_mixed_history_preserves_snapshot_modes(
    isolated_engine,
    limit,
):
    results = [
        make_result(
            T0 + timedelta(seconds=index),
            mode=mode,
            alert_count=index,
        )
        for index, mode in enumerate(MODES)
    ]

    ids = persist(
        isolated_engine,
        *reversed(results),
    )

    with Session(isolated_engine) as session:
        assert get_latest_monitoring_snapshot(
            session,
        ) == (ids[0], results[-1])

        assert get_latest_monitoring_snapshots(
            session,
            limit=limit,
        ) == list(reversed(results))[:limit]


@pytest.mark.parametrize("mode", MODES)
def test_transaction_rollback(
    isolated_engine,
    mode,
):
    original = make_result(
        mode=mode,
        alert_count=2,
    )

    with Session(isolated_engine) as session:
        snapshot_id = save_monitoring_snapshot(
            session,
            original,
        )

        assert get_monitoring_snapshot(
            session,
            snapshot_id,
        ) == original

        session.rollback()

    with Session(isolated_engine) as session:
        assert get_monitoring_snapshot(
            session,
            snapshot_id,
        ) is None

        assert get_latest_monitoring_snapshot(
            session,
        ) is None

        assert get_latest_monitoring_snapshots(
            session,
        ) == []

        assert evidence_count(session) == 0


@pytest.mark.parametrize("mode", MODES)
def test_database_reopen(
    isolated_engine,
    mode,
):
    original = make_result(
        mode=mode,
        alert_count=2,
    )

    snapshot_id, = persist(
        isolated_engine,
        original,
    )

    url = isolated_engine.url

    isolated_engine.dispose()

    reopened = create_engine(url)

    try:
        with Session(reopened) as session:
            assert get_monitoring_snapshot(
                session,
                snapshot_id,
            ) == original

    finally:
        reopened.dispose()


@pytest.mark.parametrize(
    "corruption,match",
    [
        (
            "legacy_with_evidence",
            "Legacy snapshot contains completeness evidence",
        ),
        (
            "invalid_category",
            "invalid_category",
        ),
        (
            "invalid_whitespace",
            None,
        ),
    ],
)
@pytest.mark.parametrize(
    "retrieval",
    ["by_id", "latest", "history"],
)
def test_corrupted_evidence_rejected(
    isolated_engine,
    corruption,
    match,
    retrieval,
):
    snapshot_id, = persist(
        isolated_engine,
        make_result(),
    )

    with Session(isolated_engine) as session:
        record = session.get(
            MonitoringSnapshotRecord,
            snapshot_id,
        )

        if corruption == "legacy_with_evidence":
            record.has_completeness = False

        elif corruption == "invalid_category":
            record.evaluation_evidence[0].category = (
                "invalid_category"
            )

        else:
            record.evaluation_evidence[0].metric = chr(9)

        session.commit()

    with Session(isolated_engine) as session:
        with pytest.raises(ValueError, match=match):
            if retrieval == "by_id":
                get_monitoring_snapshot(
                    session,
                    snapshot_id,
                )

            elif retrieval == "latest":
                get_latest_monitoring_snapshot(session)

            else:
                get_latest_monitoring_snapshots(session)


@pytest.mark.parametrize("snapshot_count", [1, 10, 50])
@pytest.mark.parametrize("alert_count", [0, 1, 10])
@pytest.mark.parametrize("evidence_size", [1, 10, 50])
def test_history_query_count_is_bounded(
    isolated_engine,
    snapshot_count,
    alert_count,
    evidence_size,
):
    evidence = tuple(
        make_evidence(
            key=(
                "greek_exposure",
                "Gross gamma",
                "SPY",
                f"P{index:04d}",
            ),
        )
        for index in range(evidence_size)
    )

    results = [
        make_result(
            T0 + timedelta(seconds=index),
            evidence=evidence,
            alert_count=alert_count,
        )
        for index in range(snapshot_count)
    ]

    persist(
        isolated_engine,
        *results,
    )

    statements = []

    def capture(
        connection,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(
        isolated_engine,
        "before_cursor_execute",
        capture,
    )

    try:
        with Session(isolated_engine) as session:
            restored = get_latest_monitoring_snapshots(
                session,
                limit=snapshot_count,
            )

            assert restored == list(reversed(results))

        assert len(statements) == 2

    finally:
        event.remove(
            isolated_engine,
            "before_cursor_execute",
            capture,
        )


def test_missing_snapshot_does_not_load_evidence(
    isolated_engine,
):
    statements = []

    def capture(
        connection,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(
        isolated_engine,
        "before_cursor_execute",
        capture,
    )

    try:
        with Session(isolated_engine) as session:
            assert get_monitoring_snapshot(
                session,
                999999,
            ) is None

        assert len(statements) == 1

    finally:
        event.remove(
            isolated_engine,
            "before_cursor_execute",
            capture,
        )
