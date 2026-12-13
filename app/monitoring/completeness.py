from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from types import MappingProxyType

from app.monitoring.models import AlertCategory


AlertIdentity = tuple[str, str, str, str]


FINANCIAL_AVAILABILITY_KEY: AlertIdentity = (
    AlertCategory.RISK_LIMIT.value,
    "Financial evaluation unavailable",
    "",
    "",
)


class EvaluationState(str, Enum):
    """Availability of evaluation evidence for an alert identity."""

    EVALUATED = "evaluated"
    UNAVAILABLE = "unavailable"
    NOT_EVALUATED = "not_evaluated"


def _utc_timestamp(value: datetime) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(
            "evaluated_at must be a timezone-aware datetime."
        )

    return value.astimezone(timezone.utc)


def _validate_identity(
    identity: AlertIdentity,
) -> AlertIdentity:
    if (
        not isinstance(identity, tuple)
        or len(identity) != 4
        or not all(
            isinstance(component, str)
            for component in identity
        )
    ):
        raise ValueError(
            "Alert identity must contain four strings."
        )

    category, metric, symbol, position_id = identity

    AlertCategory(category)

    if not metric.strip():
        raise ValueError("Alert metric cannot be empty.")

    if symbol and not symbol.strip():
        raise ValueError(
            "Underlying symbol cannot contain only whitespace."
        )

    if position_id and not position_id.strip():
        raise ValueError(
            "Position ID cannot contain only whitespace."
        )

    if position_id and not symbol:
        raise ValueError(
            "Position-scoped evidence requires an underlying symbol."
        )

    return identity


@dataclass(frozen=True)
class AlertEvaluationEvidence:
    """Evaluation evidence for one exact alert identity.

    Successful evaluation does not independently establish
    that an alert condition has cleared.
    """

    alert_key: AlertIdentity
    state: EvaluationState
    diagnostic: str | None = None
    condition_cleared: bool = False

    def __post_init__(self) -> None:
        _validate_identity(self.alert_key)

        if not isinstance(self.state, EvaluationState):
            raise TypeError(
                "state must be an EvaluationState."
            )

        if self.diagnostic is not None and (
            not isinstance(self.diagnostic, str)
            or not self.diagnostic.strip()
        ):
            raise ValueError(
                "diagnostic must be a nonempty string or None."
            )

        if (
            self.state == EvaluationState.UNAVAILABLE
            and self.diagnostic is None
        ):
            raise ValueError(
                "Unavailable evaluation requires a diagnostic."
            )

        if not isinstance(self.condition_cleared, bool):
            raise TypeError(
                "condition_cleared must be a boolean."
            )

        if self.condition_cleared:
            if self.state is not EvaluationState.EVALUATED:
                raise ValueError(
                    "Clearance requires successful evaluation."
                )

            if self.diagnostic is None:
                raise ValueError(
                    "Clearance requires a diagnostic."
                )

    @property
    def evaluated(self) -> bool:
        return self.state == EvaluationState.EVALUATED


@dataclass(frozen=True)
class MonitoringCompleteness:
    """Immutable evaluation evidence for a monitoring cycle.

    Missing evidence is conservatively treated as NOT_EVALUATED.
    No wildcard or parent-scope inheritance is performed.
    """

    evaluated_at: datetime
    evidence: tuple[AlertEvaluationEvidence, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "evaluated_at",
            _utc_timestamp(self.evaluated_at),
        )

        if not isinstance(self.evidence, tuple):
            raise TypeError("evidence must be a tuple.")

        index = {}

        for item in self.evidence:
            if not isinstance(
                item,
                AlertEvaluationEvidence,
            ):
                raise TypeError(
                    "Evidence entries must be "
                    "AlertEvaluationEvidence objects."
                )

            if item.alert_key in index:
                raise ValueError(
                    "Duplicate evaluation evidence: "
                    f"{item.alert_key!r}"
                )

            index[item.alert_key] = item

        object.__setattr__(
            self,
            "_index",
            MappingProxyType(index),
        )

    def evidence_for(
        self,
        alert_key: AlertIdentity,
    ) -> AlertEvaluationEvidence | None:
        return self._index.get(
            _validate_identity(alert_key)
        )

    def state_for(
        self,
        alert_key: AlertIdentity,
    ) -> EvaluationState:
        item = self.evidence_for(alert_key)

        if item is None:
            return EvaluationState.NOT_EVALUATED

        return item.state

    def was_evaluated(
        self,
        alert_key: AlertIdentity,
    ) -> bool:
        return (
            self.state_for(alert_key)
            == EvaluationState.EVALUATED
        )

    def can_resolve(
        self,
        alert_key: AlertIdentity,
    ) -> bool:
        """Require explicit clearance for the exact identity."""

        item = self.evidence_for(alert_key)

        return (
            item is not None
            and item.state is EvaluationState.EVALUATED
            and item.condition_cleared
        )

    @property
    def cleared_count(self) -> int:
        return sum(
            item.condition_cleared
            for item in self.evidence
        )

    @property
    def evidence_count(self) -> int:
        return len(self.evidence)

    @property
    def evaluated_count(self) -> int:
        return sum(
            item.state == EvaluationState.EVALUATED
            for item in self.evidence
        )

    @property
    def unavailable_count(self) -> int:
        return sum(
            item.state == EvaluationState.UNAVAILABLE
            for item in self.evidence
        )

    @property
    def not_evaluated_count(self) -> int:
        return sum(
            item.state == EvaluationState.NOT_EVALUATED
            for item in self.evidence
        )

    def __reduce__(self):
        # Reconstruct through the validated public constructor.
        # The immutable lookup index is derived, not serialized.
        return (
            type(self),
            (self.evaluated_at, self.evidence),
        )
