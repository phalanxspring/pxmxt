"""Independent portfolio expiration assessment domain models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from math import isfinite

from app.analytics.portfolio import OptionLeg, Portfolio
from app.analytics.portfolio_provenance import (
    portfolio_fingerprint,
    validate_portfolio_fingerprint,
)
from app.data.product_policy import ProductPolicyError
from app.expiration_time import ExpirationTimeError
from app.market_calendar import MarketCalendarError


class ExpirationStatus(str, Enum):
    ACTIVE = "active"
    APPROACHING_EXPIRATION = "approaching_expiration"
    IMMINENT_EXPIRATION = "imminent_expiration"
    RECONCILIATION_REQUIRED = "reconciliation_required"
    TIMING_UNAVAILABLE = "timing_unavailable"


_STATUS_PRIORITY = {
    ExpirationStatus.ACTIVE: 0,
    ExpirationStatus.APPROACHING_EXPIRATION: 1,
    ExpirationStatus.IMMINENT_EXPIRATION: 2,
    ExpirationStatus.TIMING_UNAVAILABLE: 3,
    ExpirationStatus.RECONCILIATION_REQUIRED: 4,
}


def _utc_timestamp(
    value: datetime,
    name: str,
) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(
            f"{name} must be a timezone-aware datetime."
        )

    return value.astimezone(timezone.utc)


def _nonnegative_seconds(
    value: float,
    name: str,
) -> float:
    if isinstance(value, bool) or not isinstance(
        value, (int, float)
    ):
        raise ValueError(
            f"{name} must be a finite nonnegative number."
        )

    try:
        valid = isfinite(value) and value >= 0
    except (OverflowError, TypeError, ValueError):
        valid = False

    if not valid:
        raise ValueError(
            f"{name} must be a finite nonnegative number."
        )

    return float(value)


def _required_text(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{name} must be a nonempty string."
        )

    return value


@dataclass(frozen=True)
class ExpirationThresholds:
    """Elapsed-time thresholds, expressed in seconds."""

    warning_seconds: float = 86400.0
    critical_seconds: float = 3600.0

    def __post_init__(self) -> None:
        warning = _nonnegative_seconds(
            self.warning_seconds,
            "warning_seconds",
        )
        critical = _nonnegative_seconds(
            self.critical_seconds,
            "critical_seconds",
        )

        if critical > warning:
            raise ValueError(
                "critical_seconds cannot exceed "
                "warning_seconds."
            )

        object.__setattr__(
            self, "warning_seconds", warning
        )
        object.__setattr__(
            self, "critical_seconds", critical
        )

    def classify(
        self,
        remaining_seconds: float,
    ) -> ExpirationStatus:
        remaining = _nonnegative_seconds(
            remaining_seconds,
            "remaining_seconds",
        )

        if remaining == 0:
            return ExpirationStatus.RECONCILIATION_REQUIRED

        if remaining <= self.critical_seconds:
            return ExpirationStatus.IMMINENT_EXPIRATION

        if remaining <= self.warning_seconds:
            return ExpirationStatus.APPROACHING_EXPIRATION

        return ExpirationStatus.ACTIVE


@dataclass(frozen=True)
class LegExpirationAssessment:
    """Expiration timing for one recorded option leg."""

    leg_index: int
    evaluated_at: datetime
    status: ExpirationStatus
    valuation_expiry_at: datetime | None = None
    remaining_seconds: float | None = None
    diagnostic: str | None = None

    def __post_init__(self) -> None:
        if (
            isinstance(self.leg_index, bool)
            or not isinstance(self.leg_index, int)
            or self.leg_index < 0
        ):
            raise ValueError(
                "leg_index must be a nonnegative integer."
            )

        evaluated_at = _utc_timestamp(
            self.evaluated_at,
            "evaluated_at",
        )

        object.__setattr__(
            self, "evaluated_at", evaluated_at
        )

        if not isinstance(
            self.status, ExpirationStatus
        ):
            raise ValueError(
                "status must be an ExpirationStatus."
            )

        if self.diagnostic is not None:
            _required_text(
                self.diagnostic, "diagnostic"
            )

        if self.status is ExpirationStatus.TIMING_UNAVAILABLE:
            if (
                self.valuation_expiry_at is not None
                or self.remaining_seconds is not None
            ):
                raise ValueError(
                    "Unavailable timing cannot contain "
                    "resolved expiration values."
                )

            _required_text(
                self.diagnostic, "diagnostic"
            )
            return

        if (
            self.valuation_expiry_at is None
            or self.remaining_seconds is None
        ):
            raise ValueError(
                "Resolved timing requires an expiration "
                "timestamp and remaining seconds."
            )

        expiry = _utc_timestamp(
            self.valuation_expiry_at,
            "valuation_expiry_at",
        )

        remaining = _nonnegative_seconds(
            self.remaining_seconds,
            "remaining_seconds",
        )

        expected = max(
            0.0,
            (expiry - evaluated_at).total_seconds(),
        )

        if remaining != expected:
            raise ValueError(
                "remaining_seconds does not match "
                "the expiration timestamps."
            )

        reconciliation_required = (
            self.status
            is ExpirationStatus.RECONCILIATION_REQUIRED
        )

        if reconciliation_required != (remaining == 0):
            raise ValueError(
                "Expiration status is inconsistent "
                "with remaining time."
            )

        object.__setattr__(
            self, "valuation_expiry_at", expiry
        )
        object.__setattr__(
            self, "remaining_seconds", remaining
        )

    @property
    def reconciliation_required(self) -> bool:
        return (
            self.status
            is ExpirationStatus.RECONCILIATION_REQUIRED
        )

    @property
    def timing_available(self) -> bool:
        return (
            self.status
            is not ExpirationStatus.TIMING_UNAVAILABLE
        )

    @property
    def fractional_days(self) -> float | None:
        if self.remaining_seconds is None:
            return None

        return self.remaining_seconds / 86400.0


@dataclass(frozen=True)
class PositionExpirationAssessment:
    """Expiration assessment for one open position."""

    position_id: str
    underlying_symbol: str
    evaluated_at: datetime
    legs: tuple[LegExpirationAssessment, ...]

    def __post_init__(self) -> None:
        _required_text(
            self.position_id, "position_id"
        )

        symbol = _required_text(
            self.underlying_symbol,
            "underlying_symbol",
        ).strip().upper()

        object.__setattr__(
            self, "underlying_symbol", symbol
        )

        evaluated_at = _utc_timestamp(
            self.evaluated_at,
            "evaluated_at",
        )

        object.__setattr__(
            self, "evaluated_at", evaluated_at
        )

        if not isinstance(self.legs, tuple) or not self.legs:
            raise ValueError(
                "legs must be a nonempty tuple."
            )

        for index, leg in enumerate(self.legs):
            if not isinstance(
                leg, LegExpirationAssessment
            ):
                raise ValueError(
                    "Invalid leg expiration assessment."
                )

            if leg.leg_index != index:
                raise ValueError(
                    "Leg indexes must be contiguous "
                    "and ordered."
                )

            if leg.evaluated_at != evaluated_at:
                raise ValueError(
                    "Leg assessment timestamp mismatch."
                )

    @property
    def status(self) -> ExpirationStatus:
        return max(
            (leg.status for leg in self.legs),
            key=_STATUS_PRIORITY.__getitem__,
        )

    @property
    def leg_count(self) -> int:
        return len(self.legs)

    @property
    def reconciliation_leg_count(self) -> int:
        return sum(
            leg.reconciliation_required
            for leg in self.legs
        )

    @property
    def unavailable_leg_count(self) -> int:
        return sum(
            not leg.timing_available
            for leg in self.legs
        )

    @property
    def minimum_known_remaining_seconds(
        self,
    ) -> float | None:
        return min(
            (
                leg.remaining_seconds
                for leg in self.legs
                if leg.remaining_seconds is not None
            ),
            default=None,
        )


@dataclass(frozen=True)
class PortfolioExpirationAssessment:
    """Independent expiration assessment of a portfolio."""

    evaluated_at: datetime
    positions: tuple[PositionExpirationAssessment, ...]
    portfolio_fingerprint: str | None = None

    def __post_init__(self) -> None:
        validate_portfolio_fingerprint(
            self.portfolio_fingerprint
        )

        evaluated_at = _utc_timestamp(
            self.evaluated_at,
            "evaluated_at",
        )

        object.__setattr__(
            self, "evaluated_at", evaluated_at
        )

        if not isinstance(self.positions, tuple):
            raise ValueError(
                "positions must be a tuple."
            )

        seen: set[str] = set()

        for position in self.positions:
            if not isinstance(
                position,
                PositionExpirationAssessment,
            ):
                raise ValueError(
                    "Invalid position expiration assessment."
                )

            if position.position_id in seen:
                raise ValueError(
                    "Duplicate position expiration "
                    f"assessment: {position.position_id}"
                )

            seen.add(position.position_id)

            if position.evaluated_at != evaluated_at:
                raise ValueError(
                    "Position assessment timestamp mismatch."
                )

    @property
    def status(self) -> ExpirationStatus:
        return max(
            (
                position.status
                for position in self.positions
            ),
            key=_STATUS_PRIORITY.__getitem__,
            default=ExpirationStatus.ACTIVE,
        )

    @property
    def position_count(self) -> int:
        return len(self.positions)

    @property
    def leg_count(self) -> int:
        return sum(
            position.leg_count
            for position in self.positions
        )

    @property
    def reconciliation_position_count(self) -> int:
        return sum(
            position.reconciliation_leg_count > 0
            for position in self.positions
        )

    @property
    def reconciliation_leg_count(self) -> int:
        return sum(
            position.reconciliation_leg_count
            for position in self.positions
        )

    @property
    def unavailable_position_count(self) -> int:
        return sum(
            position.unavailable_leg_count > 0
            for position in self.positions
        )

    @property
    def unavailable_leg_count(self) -> int:
        return sum(
            position.unavailable_leg_count
            for position in self.positions
        )

    @property
    def minimum_known_remaining_seconds(
        self,
    ) -> float | None:
        return min(
            (
                position.minimum_known_remaining_seconds
                for position in self.positions
                if position.minimum_known_remaining_seconds
                is not None
            ),
            default=None,
        )


def _unavailable_leg_assessment(
    *,
    leg_index: int,
    evaluated_at: datetime,
    diagnostic: str,
) -> LegExpirationAssessment:
    """Retain a leg whose expiration timing cannot be resolved."""

    return LegExpirationAssessment(
        leg_index=leg_index,
        evaluated_at=evaluated_at,
        status=ExpirationStatus.TIMING_UNAVAILABLE,
        diagnostic=diagnostic,
    )


def _assess_leg_expiration(
    leg: OptionLeg,
    *,
    leg_index: int,
    evaluated_at: datetime,
    thresholds: ExpirationThresholds,
) -> LegExpirationAssessment:
    """Resolve one leg without requiring financial valuation."""

    if leg.contract is None:
        return _unavailable_leg_assessment(
            leg_index=leg_index,
            evaluated_at=evaluated_at,
            diagnostic="Contract metadata unavailable.",
        )

    try:
        timing = leg.resolve_timing(
            evaluated_at=evaluated_at,
        )

    except ProductPolicyError:
        return _unavailable_leg_assessment(
            leg_index=leg_index,
            evaluated_at=evaluated_at,
            diagnostic=(
                "Contract is outside the supported "
                "expiration model."
            ),
        )

    except ExpirationTimeError:
        return _unavailable_leg_assessment(
            leg_index=leg_index,
            evaluated_at=evaluated_at,
            diagnostic=(
                "Contract expiration timing could not "
                "be resolved."
            ),
        )

    except MarketCalendarError:
        return _unavailable_leg_assessment(
            leg_index=leg_index,
            evaluated_at=evaluated_at,
            diagnostic="Market calendar unavailable.",
        )

    if timing.evaluated_at != evaluated_at:
        raise ValueError(
            "Expiration resolver timestamp mismatch."
        )

    status = thresholds.classify(
        timing.remaining_seconds
    )

    return LegExpirationAssessment(
        leg_index=leg_index,
        evaluated_at=evaluated_at,
        status=status,
        valuation_expiry_at=timing.valuation_expiry_at,
        remaining_seconds=timing.remaining_seconds,
    )


def assess_portfolio_expiration(
    portfolio: Portfolio,
    *,
    evaluated_at: datetime,
    thresholds: ExpirationThresholds | None = None,
) -> PortfolioExpirationAssessment:
    """Assess all recorded option legs independently of valuation.

    Expired legs remain present and require reconciliation.
    Expected contract and calendar failures produce explicit
    unavailable-timing assessments.

    This function does not establish actual exercise, assignment,
    settlement, or broker-confirmed position closure.
    """

    if not isinstance(portfolio, Portfolio):
        raise TypeError("Expected Portfolio.")

    instant = _utc_timestamp(
        evaluated_at,
        "evaluated_at",
    )

    if thresholds is None:
        thresholds = ExpirationThresholds()

    if not isinstance(
        thresholds,
        ExpirationThresholds,
    ):
        raise TypeError(
            "Expected ExpirationThresholds."
        )

    fingerprint = portfolio_fingerprint(portfolio)

    positions = []

    for position in portfolio.positions:
        legs = tuple(
            _assess_leg_expiration(
                leg,
                leg_index=index,
                evaluated_at=instant,
                thresholds=thresholds,
            )
            for index, leg in enumerate(position.legs)
        )

        positions.append(
            PositionExpirationAssessment(
                position_id=position.position_id,
                underlying_symbol=position.underlying_symbol,
                evaluated_at=instant,
                legs=legs,
            )
        )

    return PortfolioExpirationAssessment(
        evaluated_at=instant,
        positions=tuple(positions),
        portfolio_fingerprint=fingerprint,
    )
