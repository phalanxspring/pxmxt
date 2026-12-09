
from app.analytics.exceptions import FinancialMarketDataError
from dataclasses import dataclass, fields as _dataclass_fields
from types import MappingProxyType
from datetime import date, datetime, timezone
from math import isfinite
from enum import Enum as _RiskObservationEnum
from collections import Counter

from app.market_time import exchange_date
from app.analytics.portfolio import (
    Portfolio,
    PortfolioGreeks,
    PortfolioGreekBreakdown,
    PortfolioExposure,
    calculate_portfolio_greek_breakdown,
    portfolio_exposure,
)
from app.analytics.portfolio_provenance import (
    portfolio_fingerprint,
    validate_portfolio_fingerprint,
)
from app.analytics.risk import (
    PortfolioRisk,
    assess_portfolio_risk,
)
from app.analytics.concentration import (
    PortfolioConcentration,
    analyze_portfolio_concentration,
)
from app.analytics.stress import (
    StressScenario,
    MultiUnderlyingStressScenario,
)
from app.analytics.scenario_comparison import (
    ScenarioComparisonResult,
    compare_stress_scenarios,
)


_GREEK_LIMIT_FIELDS = (
    "max_abs_delta",
    "max_abs_gamma",
    "max_abs_theta",
    "max_abs_vega",
    "max_abs_rho",
    "max_gross_delta",
    "max_gross_gamma",
    "max_gross_theta",
    "max_gross_vega",
    "max_gross_rho",
)


def _is_finite_number(value: object) -> bool:
    """Validate supported finite numeric values without coercion."""

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
    ):
        return False

    try:
        return isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def _is_nonnegative_finite_number(value: object) -> bool:
    """Validate finite nonnegative risk measurements."""

    return _is_finite_number(value) and value >= 0.0


def _absolute_risk_observation(value: object) -> float | None:
    """Return absolute exposure only after numeric validation."""

    if not _is_finite_number(value):
        return None

    return abs(value)


@dataclass(frozen=True)
class GreekExposureLimits:
    """Optional net and gross limits in native Greek units."""

    max_abs_delta: float | None = None
    max_abs_gamma: float | None = None
    max_abs_theta: float | None = None
    max_abs_vega: float | None = None
    max_abs_rho: float | None = None

    max_gross_delta: float | None = None
    max_gross_gamma: float | None = None
    max_gross_theta: float | None = None
    max_gross_vega: float | None = None
    max_gross_rho: float | None = None

    def __post_init__(self):
        for name in _GREEK_LIMIT_FIELDS:
            value = getattr(self, name)

            if value is None:
                continue

            if not _is_nonnegative_finite_number(value):
                raise ValueError(
                    f"{name} must be a finite nonnegative number."
                )

    @property
    def enabled(self) -> bool:
        """Whether at least one threshold is configured."""

        return any(
            getattr(self, name) is not None
            for name in _GREEK_LIMIT_FIELDS
        )


def _normalize_limit_symbol(symbol: str) -> str:
    """Normalize symbols consistently with portfolio option legs."""

    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError(
            "Underlying symbol must be a nonempty string."
        )

    return symbol.strip().upper()


@dataclass(frozen=True)
class UnderlyingGreekLimitConfig:
    """Explicit Greek limit configuration for one underlying."""

    underlying_symbol: str
    limits: GreekExposureLimits

    def __post_init__(self):
        object.__setattr__(
            self,
            "underlying_symbol",
            _normalize_limit_symbol(self.underlying_symbol),
        )

        if not isinstance(self.limits, GreekExposureLimits):
            raise ValueError(
                "Underlying limits must be GreekExposureLimits."
            )


@dataclass(frozen=True)
class PositionGreekLimitConfig:
    """Explicit Greek limit configuration for one position.

    Position identifiers preserve their exact original values
    and are matched case-sensitively.
    """

    position_id: str
    limits: GreekExposureLimits

    def __post_init__(self):
        if (
            not isinstance(self.position_id, str)
            or not self.position_id.strip()
        ):
            raise ValueError(
                "Position ID must be a nonempty string."
            )

        if not isinstance(self.limits, GreekExposureLimits):
            raise ValueError(
                "Position limits must be GreekExposureLimits."
            )


@dataclass(frozen=True)
class RiskLimitConfig:
    """Configurable portfolio, underlying and position risk limits."""

    max_total_max_loss: float | None = None
    max_total_capital_at_risk: float | None = None
    max_buying_power_requirement: float | None = None

    max_abs_delta: float | None = None
    max_abs_gamma: float | None = None
    max_abs_vega: float | None = None
    max_abs_rho: float | None = None

    max_underlying_risk_pct: float = 35.0
    max_position_risk_pct: float = 25.0

    max_stress_loss: float | None = None

    warning_threshold_pct: float = 80.0

    # Absolute net portfolio theta, measured in USD/year.
    max_abs_theta: float | None = None

    # Gross limits sum absolute contract-scaled leg exposures.
    # All values use the pricing model's native Greek units.
    max_gross_delta: float | None = None
    max_gross_gamma: float | None = None
    max_gross_theta: float | None = None
    max_gross_vega: float | None = None
    max_gross_rho: float | None = None

    default_underlying_greek_limits: GreekExposureLimits | None = None

    underlying_greek_limits: tuple[
        UnderlyingGreekLimitConfig, ...
    ] = ()

    default_position_greek_limits: GreekExposureLimits | None = None

    position_greek_limits: tuple[
        PositionGreekLimitConfig, ...
    ] = ()

    def __post_init__(self):
        optional_limits = (
            ("Maximum total loss", self.max_total_max_loss),
            (
                "Maximum capital at risk",
                self.max_total_capital_at_risk,
            ),
            (
                "Maximum buying power requirement",
                self.max_buying_power_requirement,
            ),
            ("Maximum absolute delta", self.max_abs_delta),
            ("Maximum absolute gamma", self.max_abs_gamma),
            ("Maximum absolute theta", self.max_abs_theta),
            ("Maximum absolute vega", self.max_abs_vega),
            ("Maximum absolute rho", self.max_abs_rho),
            ("Maximum gross delta", self.max_gross_delta),
            ("Maximum gross gamma", self.max_gross_gamma),
            ("Maximum gross theta", self.max_gross_theta),
            ("Maximum gross vega", self.max_gross_vega),
            ("Maximum gross rho", self.max_gross_rho),
            ("Maximum stress loss", self.max_stress_loss),
        )

        for name, value in optional_limits:
            if value is None:
                continue

            if not _is_nonnegative_finite_number(value):
                raise ValueError(
                    f"{name} must be a finite nonnegative number."
                )

        for name, value in (
            (
                "Maximum underlying risk percentage",
                self.max_underlying_risk_pct,
            ),
            (
                "Maximum position risk percentage",
                self.max_position_risk_pct,
            ),
        ):
            if (
                not _is_nonnegative_finite_number(value)
                or value > 100.0
            ):
                raise ValueError(
                    f"{name} must be between 0 and 100."
                )

        if (
            not _is_finite_number(self.warning_threshold_pct)
            or not 0.0 < self.warning_threshold_pct <= 100.0
        ):
            raise ValueError(
                "Warning threshold must be greater than 0 "
                "and no greater than 100."
            )

        if (
            self.default_underlying_greek_limits is not None
            and not isinstance(
                self.default_underlying_greek_limits,
                GreekExposureLimits,
            )
        ):
            raise ValueError(
                "Default underlying limits must be "
                "GreekExposureLimits."
            )

        if not isinstance(self.underlying_greek_limits, tuple):
            raise ValueError(
                "Underlying Greek limit configurations "
                "must be a tuple."
            )

        if not all(
            isinstance(entry, UnderlyingGreekLimitConfig)
            for entry in self.underlying_greek_limits
        ):
            raise ValueError(
                "All underlying limit entries must be "
                "UnderlyingGreekLimitConfig objects."
            )

        symbols = tuple(
            entry.underlying_symbol
            for entry in self.underlying_greek_limits
        )

        if len(symbols) != len(set(symbols)):
            raise ValueError(
                "Underlying Greek limit symbols must be unique."
            )

        if (
            self.default_position_greek_limits is not None
            and not isinstance(
                self.default_position_greek_limits,
                GreekExposureLimits,
            )
        ):
            raise ValueError(
                "Default position limits must be "
                "GreekExposureLimits."
            )

        if not isinstance(self.position_greek_limits, tuple):
            raise ValueError(
                "Position Greek limit configurations "
                "must be a tuple."
            )

        if not all(
            isinstance(entry, PositionGreekLimitConfig)
            for entry in self.position_greek_limits
        ):
            raise ValueError(
                "All position limit entries must be "
                "PositionGreekLimitConfig objects."
            )

        position_ids = tuple(
            entry.position_id
            for entry in self.position_greek_limits
        )

        if len(position_ids) != len(set(position_ids)):
            raise ValueError(
                "Position Greek limit IDs must be unique."
            )

        self._build_lookup_indexes()

    def _build_lookup_indexes(self) -> None:
        """Construct immutable indexes from validated entries."""

        object.__setattr__(
            self,
            "_underlying_greek_limit_index",
            MappingProxyType({
                entry.underlying_symbol: entry.limits
                for entry in self.underlying_greek_limits
            }),
        )

        object.__setattr__(
            self,
            "_position_greek_limit_index",
            MappingProxyType({
                entry.position_id: entry.limits
                for entry in self.position_greek_limits
            }),
        )

    def __getstate__(self) -> dict:
        """Serialize authoritative configuration, not indexes."""

        return {
            field.name: getattr(self, field.name)
            for field in _dataclass_fields(self)
        }

    def __setstate__(self, state: dict) -> None:
        """Restore an uninitialized configuration and validated indexes."""

        if vars(self):
            raise AttributeError(
                "Cannot restore an initialized RiskLimitConfig."
            )

        configuration = type(self)(**state)

        for field in _dataclass_fields(configuration):
            object.__setattr__(
                self,
                field.name,
                getattr(configuration, field.name),
            )

        self._build_lookup_indexes()

    def greek_limits_for_underlying(
        self,
        underlying_symbol: str,
    ) -> GreekExposureLimits | None:
        """Resolve explicit configuration before the default.

        An explicit configuration replaces the complete default.
        An empty explicit configuration disables scoped limits
        for that underlying.
        """

        symbol = _normalize_limit_symbol(underlying_symbol)

        return self._underlying_greek_limit_index.get(
            symbol,
            self.default_underlying_greek_limits,
        )

    def greek_limits_for_position(
        self,
        position_id: str,
    ) -> GreekExposureLimits | None:
        """Resolve explicit position configuration before default.

        Position IDs are matched exactly without normalization.

        An explicit configuration replaces the complete default.
        An empty explicit configuration disables position-level
        Greek limits for that position.
        """

        if (
            not isinstance(position_id, str)
            or not position_id.strip()
        ):
            raise ValueError(
                "Position ID must be a nonempty string."
            )

        return self._position_greek_limit_index.get(
            position_id,
            self.default_position_greek_limits,
        )


class RiskObservationState(str, _RiskObservationEnum):
    """Semantic state of a financial risk observation."""

    QUANTIFIED = "quantified"
    STRUCTURALLY_UNBOUNDED = "structurally_unbounded"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class RiskCheck:
    """Result of evaluating a portfolio or scoped risk condition.

    Metric names remain independent of underlying and position
    identifiers so monitoring can compare equivalent conditions.
    """

    metric: str
    status: str
    observed: float | None
    limit: float | None
    unit: str
    message: str

    underlying_symbol: str | None = None
    position_id: str | None = None
    observation_state: RiskObservationState | None = None

    def __post_init__(self):
        state = self.observation_state

        if state is not None and not isinstance(
            state, RiskObservationState
        ):
            raise TypeError("Invalid risk observation state.")

        if state == RiskObservationState.STRUCTURALLY_UNBOUNDED:
            if self.observed is not None:
                raise ValueError(
                    "Structurally unbounded observations "
                    "must not have a numeric value."
                )

            if self.status.strip().upper() != "BREACH":
                raise ValueError(
                    "Structurally unbounded risk must be a breach."
                )

        if state == RiskObservationState.QUANTIFIED:
            if not _is_finite_number(self.observed):
                raise ValueError(
                    "Quantified observations must be finite."
                )

        if self.underlying_symbol is not None:
            object.__setattr__(
                self,
                "underlying_symbol",
                _normalize_limit_symbol(self.underlying_symbol),
            )

        if self.position_id is not None:
            if (
                not isinstance(self.position_id, str)
                or not self.position_id.strip()
            ):
                raise ValueError(
                    "Position ID must be a nonempty string."
                )

            if self.underlying_symbol is None:
                raise ValueError(
                    "Position-specific risk checks require "
                    "an underlying symbol."
                )

    @property
    def effective_observation_state(self) -> RiskObservationState:
        """Resolve explicit or backward-compatible observation semantics."""

        if self.observation_state is not None:
            return self.observation_state

        if _is_finite_number(self.observed):
            return RiskObservationState.QUANTIFIED

        return RiskObservationState.UNAVAILABLE

    @property
    def identity(self) -> tuple[str, str, str]:
        """Stable metric and scope identity."""

        return (
            self.metric,
            self.underlying_symbol or "",
            self.position_id or "",
        )

    @property
    def scope(self) -> str:
        """Return portfolio, underlying or position scope."""

        if self.position_id is not None:
            return "position"

        if self.underlying_symbol is not None:
            return "underlying"

        return "portfolio"



RiskCheckIdentity = tuple[str, str, str]


@dataclass(frozen=True)
class RiskCheckManifest:
    """Immutable expected financial risk-check identities."""

    expected_identities: tuple[RiskCheckIdentity, ...]

    def __post_init__(self):
        if not isinstance(self.expected_identities, tuple):
            raise TypeError("Expected identities must be a tuple.")

        if not self.expected_identities:
            raise ValueError("Expected identities must not be empty.")

        for identity in self.expected_identities:
            if (
                not isinstance(identity, tuple)
                or len(identity) != 3
                or any(
                    not isinstance(value, str)
                    for value in identity
                )
            ):
                raise ValueError("Invalid risk-check identity.")

            metric, symbol, position_id = identity

            if not metric.strip():
                raise ValueError("Risk-check metric is required.")

            if symbol and symbol != _normalize_limit_symbol(symbol):
                raise ValueError("Underlying identity is not normalized.")

            if position_id and (
                not position_id.strip() or not symbol
            ):
                raise ValueError("Invalid position scope.")

        if len(set(self.expected_identities)) != len(
            self.expected_identities
        ):
            raise ValueError("Duplicate expected risk-check identity.")

        object.__setattr__(
            self,
            "expected_identities",
            tuple(sorted(self.expected_identities)),
        )


@dataclass(frozen=True)
class RiskCheckCoverage:
    """Comparison of required and supplied risk-check identities."""

    missing_identities: tuple[RiskCheckIdentity, ...]
    unexpected_identities: tuple[RiskCheckIdentity, ...]
    duplicate_identities: tuple[RiskCheckIdentity, ...]

    @property
    def complete(self) -> bool:
        return not (
            self.missing_identities
            or self.unexpected_identities
            or self.duplicate_identities
        )


@dataclass(frozen=True)
class PortfolioRiskReport:
    """Consolidated quantitative portfolio risk report."""

    valuation_date: date
    overall_status: str

    portfolio_risk: PortfolioRisk
    portfolio_greeks: PortfolioGreeks
    portfolio_exposure: tuple[PortfolioExposure, ...]
    concentration: PortfolioConcentration

    scenario_comparison: ScenarioComparisonResult | None

    checks: tuple[RiskCheck, ...]
    evaluated_at: datetime | None = None
    greek_breakdown: PortfolioGreekBreakdown | None = None
    check_manifest: RiskCheckManifest | None = None
    portfolio_fingerprint: str | None = None

    def __post_init__(self) -> None:
        validate_portfolio_fingerprint(
            self.portfolio_fingerprint
        )

    @property
    def check_coverage(self) -> RiskCheckCoverage | None:
        """Compare supplied checks against independent requirements."""

        if self.check_manifest is None:
            return None

        expected = set(self.check_manifest.expected_identities)
        counts = Counter(check.identity for check in self.checks)
        actual = set(counts)

        return RiskCheckCoverage(
            missing_identities=tuple(sorted(expected - actual)),
            unexpected_identities=tuple(sorted(actual - expected)),
            duplicate_identities=tuple(sorted(
                identity
                for identity, count in counts.items()
                if count > 1
            )),
        )

    @property
    def has_complete_check_coverage(self) -> bool:
        coverage = self.check_coverage
        return coverage is not None and coverage.complete

    @property
    def scenarios_with_expiration_crossings(self) -> int | None:
        """Number of scenarios containing expiration crossings."""

        if self.scenario_comparison is None:
            return None

        return (
            self.scenario_comparison
            .scenarios_with_expiration_crossings
        )

    @property
    def max_expiration_crossing_count(self) -> int | None:
        """Maximum crossing-leg count in any stress scenario."""

        if self.scenario_comparison is None:
            return None

        return (
            self.scenario_comparison
            .max_expiration_crossing_count
        )


def _warning_threshold_reached(
    *,
    observed: float,
    limit: float,
    warning_threshold_pct: float,
) -> bool:
    """Compare warning boundaries using exact integer arithmetic.

    Inputs must already be validated finite numeric values.
    The hard limit must be positive and the observation must
    be positive and no greater than the hard limit.

    Compare:

        observed * 100 >= limit * warning_threshold_pct

    without floating-point intermediate calculations.
    """

    observed_numerator, observed_denominator = (
        observed.as_integer_ratio()
    )

    limit_numerator, limit_denominator = (
        limit.as_integer_ratio()
    )

    percentage_numerator, percentage_denominator = (
        warning_threshold_pct.as_integer_ratio()
    )

    return (
        observed_numerator
        * 100
        * limit_denominator
        * percentage_denominator
        >=
        limit_numerator
        * percentage_numerator
        * observed_denominator
    )


def _evaluate_limit(
    *,
    metric: str,
    observed: float,
    limit: float,
    unit: str,
    warning_threshold_pct: float,
    underlying_symbol: str | None = None,
    position_id: str | None = None,
) -> RiskCheck:
    """Evaluate a metric against a configured hard limit."""

    if not _is_nonnegative_finite_number(limit):
        raise ValueError(
            "Risk limit must be a finite nonnegative number."
        )

    if (
        not _is_finite_number(warning_threshold_pct)
        or not 0.0 < warning_threshold_pct <= 100.0
    ):
        raise ValueError(
            "Warning threshold must be greater than 0 "
            "and no greater than 100."
        )

    if not _is_nonnegative_finite_number(observed):
        return RiskCheck(
            metric=metric,
            status="BREACH",
            observed=None,
            limit=limit,
            unit=unit,
            message=(
                f"{metric} is invalid or nonfinite. "
                "The configured limit cannot be verified."
            ),
            underlying_symbol=underlying_symbol,
            position_id=position_id,
        )

    if observed > limit:
        status = "BREACH"
        message = (
            f"{metric} is {observed:.2f} {unit}, "
            f"exceeding the limit of {limit:.2f} {unit}."
        )
    elif (
        limit > 0.0
        and observed > 0.0
        and (
            observed == limit
            or _warning_threshold_reached(
                observed=observed,
                limit=limit,
                warning_threshold_pct=warning_threshold_pct,
            )
        )
    ):
        status = "WARNING"
        message = (
            f"{metric} is approaching its limit: "
            f"{observed:.2f} of {limit:.2f} {unit}."
        )
    else:
        status = "PASS"
        message = (
            f"{metric} is within its configured limit."
        )

    return RiskCheck(
        metric=metric,
        status=status,
        observed=observed,
        limit=limit,
        unit=unit,
        message=message,
        underlying_symbol=underlying_symbol,
        position_id=position_id,
    )


def _evaluate_optional_limit(
    checks: list[RiskCheck],
    *,
    metric: str,
    observed: float | None,
    limit: float | None,
    unit: str,
    warning_threshold_pct: float,
    underlying_symbol: str | None = None,
    position_id: str | None = None,
    structurally_unbounded: bool = False,
):
    """Evaluate a configured limit when the metric is available."""

    if limit is None:
        return

    if structurally_unbounded:
        if observed is not None:
            raise ValueError(
                "Unbounded risk cannot have a finite observation."
            )

        checks.append(
            RiskCheck(
                metric=metric,
                status="BREACH",
                observed=None,
                limit=limit,
                unit=unit,
                message=(
                    f"{metric} is structurally unbounded "
                    "and exceeds every finite configured limit."
                ),
                underlying_symbol=underlying_symbol,
                position_id=position_id,
                observation_state=(
                    RiskObservationState.STRUCTURALLY_UNBOUNDED
                ),
            )
        )
        return

    if observed is None:
        checks.append(
            RiskCheck(
                metric=metric,
                status="BREACH",
                observed=None,
                limit=limit,
                unit=unit,
                message=(
                    f"{metric} cannot be quantified. "
                    "The configured limit cannot be verified."
                ),
                underlying_symbol=underlying_symbol,
                position_id=position_id,
            )
        )
        return

    checks.append(
        _evaluate_limit(
            metric=metric,
            observed=observed,
            limit=limit,
            unit=unit,
            warning_threshold_pct=warning_threshold_pct,
            underlying_symbol=underlying_symbol,
            position_id=position_id,
        )
    )


def _evaluate_gross_greek_limits(
    checks: list[RiskCheck],
    *,
    gross_greeks: PortfolioGreeks | None,
    limits: RiskLimitConfig,
) -> None:
    """Evaluate configured gross exposure without repricing legs."""

    configurations = (
        (
            "delta",
            "Gross delta",
            limits.max_gross_delta,
            "underlying-share equivalents",
        ),
        (
            "gamma",
            "Gross gamma",
            limits.max_gross_gamma,
            "delta change per USD underlying move",
        ),
        (
            "theta",
            "Gross theta",
            limits.max_gross_theta,
            "USD/year",
        ),
        (
            "vega",
            "Gross vega",
            limits.max_gross_vega,
            "USD per 1.00 volatility change",
        ),
        (
            "rho",
            "Gross rho",
            limits.max_gross_rho,
            "USD per 1.00 interest-rate change",
        ),
    )

    for attribute, metric, limit, unit in configurations:
        if limit is None:
            continue

        observed = (
            getattr(gross_greeks, attribute)
            if gross_greeks is not None
            else None
        )

        # Gross exposure cannot be negative.
        # Treat invalid negative values as unavailable.
        if not _is_nonnegative_finite_number(observed):
            observed = None

        _evaluate_optional_limit(
            checks,
            metric=metric,
            observed=observed,
            limit=limit,
            unit=unit,
            warning_threshold_pct=limits.warning_threshold_pct,
        )


_SCOPED_GREEK_UNITS = (
    ("delta", "underlying-share equivalents"),
    ("gamma", "delta change per USD underlying move"),
    ("theta", "USD/year"),
    ("vega", "USD per 1.00 volatility change"),
    ("rho", "USD per 1.00 interest-rate change"),
)


def _evaluate_underlying_greek_limits(
    checks: list[RiskCheck],
    *,
    portfolio: Portfolio,
    greek_breakdown: PortfolioGreekBreakdown,
    limits: RiskLimitConfig,
) -> None:
    """Evaluate independent net and gross underlying exposures.

    Only underlyings held in the portfolio are evaluated.
    Explicit configurations replace the default configuration.

    Missing or invalid configured exposures produce breaches.
    Existing priced legs are reused without additional pricing.
    """

    held_symbols = sorted({
        position.underlying_symbol
        for position in portfolio.positions
    })

    if not held_symbols:
        return

    configured_symbols = []

    for symbol in held_symbols:
        configuration = limits.greek_limits_for_underlying(
            symbol
        )

        if configuration is not None and configuration.enabled:
            configured_symbols.append(
                (symbol, configuration)
            )

    if not configured_symbols:
        return

    exposures = {}

    for entry in greek_breakdown.underlying_greeks:
        symbol = entry.underlying_symbol

        if symbol in exposures:
            raise ValueError(
                f"Duplicate underlying Greek exposure: {symbol}"
            )

        exposures[symbol] = entry

    for symbol, configuration in configured_symbols:
        exposure = exposures.get(symbol)

        for prefix, greek_attribute, label in (
            ("max_abs_", "greeks", "Absolute"),
            ("max_gross_", "gross_greeks", "Gross"),
        ):
            values = (
                getattr(exposure, greek_attribute)
                if exposure is not None
                else None
            )

            for attribute, unit in _SCOPED_GREEK_UNITS:
                limit = getattr(
                    configuration,
                    prefix + attribute,
                )

                if limit is None:
                    continue

                observed = (
                    getattr(values, attribute)
                    if values is not None
                    else None
                )

                if prefix == "max_abs_":
                    observed = _absolute_risk_observation(
                        observed
                    )

                elif not _is_nonnegative_finite_number(observed):
                    observed = None

                _evaluate_optional_limit(
                    checks,
                    metric=f"{label} {attribute}",
                    observed=observed,
                    limit=limit,
                    unit=unit,
                    warning_threshold_pct=(
                        limits.warning_threshold_pct
                    ),
                    underlying_symbol=symbol,
                )


def _evaluate_position_greek_limits(
    checks: list[RiskCheck],
    *,
    portfolio: Portfolio,
    greek_breakdown: PortfolioGreekBreakdown,
    limits: RiskLimitConfig,
) -> None:
    """Evaluate independent net and gross position exposures.

    Position identities are matched exactly.

    Only positions held in the portfolio are evaluated.
    Explicit configurations replace the default configuration.

    Missing or invalid configured exposures produce breaches.
    Existing priced legs are reused without additional pricing.
    """

    configured_positions = []

    for position in sorted(
        portfolio.positions,
        key=lambda entry: entry.position_id,
    ):
        configuration = limits.greek_limits_for_position(
            position.position_id
        )

        if configuration is not None and configuration.enabled:
            configured_positions.append(
                (position, configuration)
            )

    if not configured_positions:
        return

    exposures = {}

    for entry in greek_breakdown.position_greeks:
        position_id = entry.position_id

        if position_id in exposures:
            raise ValueError(
                f"Duplicate position Greek exposure: {position_id}"
            )

        exposures[position_id] = entry

    for position, configuration in configured_positions:
        exposure = exposures.get(position.position_id)

        if (
            exposure is not None
            and exposure.underlying_symbol
            != position.underlying_symbol
        ):
            raise ValueError(
                "Position Greek exposure underlying mismatch: "
                f"{position.position_id}"
            )

        for prefix, greek_attribute, label in (
            ("max_abs_", "greeks", "Absolute"),
            ("max_gross_", "gross_greeks", "Gross"),
        ):
            values = (
                getattr(exposure, greek_attribute)
                if exposure is not None
                else None
            )

            for attribute, unit in _SCOPED_GREEK_UNITS:
                limit = getattr(
                    configuration,
                    prefix + attribute,
                )

                if limit is None:
                    continue

                observed = (
                    getattr(values, attribute)
                    if values is not None
                    else None
                )

                if prefix == "max_abs_":
                    observed = _absolute_risk_observation(
                        observed
                    )

                elif not _is_nonnegative_finite_number(observed):
                    observed = None

                _evaluate_optional_limit(
                    checks,
                    metric=f"{label} {attribute}",
                    observed=observed,
                    limit=limit,
                    unit=unit,
                    warning_threshold_pct=(
                        limits.warning_threshold_pct
                    ),
                    underlying_symbol=position.underlying_symbol,
                    position_id=position.position_id,
                )



def _build_risk_check_manifest(
    *,
    portfolio: Portfolio,
    limits: RiskLimitConfig,
    concentration: PortfolioConcentration,
    stress_scenarios: tuple[
        StressScenario | MultiUnderlyingStressScenario, ...
    ],
) -> RiskCheckManifest:
    """Derive required identities without inspecting observed checks."""

    identities = [
        ("Unlimited or unquantified position risk", "", ""),
    ]

    def add(metric, symbol="", position_id=""):
        identities.append((metric, symbol, position_id))

    for field, metric in (
        ("max_total_max_loss", "Total maximum loss"),
        ("max_total_capital_at_risk", "Total capital at risk"),
        ("max_buying_power_requirement", "Buying power requirement"),
    ):
        if getattr(limits, field) is not None:
            add(metric)

    def add_greek_limits(configuration, symbol="", position_id=""):
        if configuration is None:
            return

        for prefix, label in (
            ("max_abs_", "Absolute"),
            ("max_gross_", "Gross"),
        ):
            for attribute in ("delta", "gamma", "theta", "vega", "rho"):
                if getattr(configuration, prefix + attribute) is not None:
                    add(
                        f"{label} {attribute}",
                        symbol,
                        position_id,
                    )

    add_greek_limits(limits)

    for symbol in sorted({
        position.underlying_symbol
        for position in portfolio.positions
    }):
        add_greek_limits(
            limits.greek_limits_for_underlying(symbol),
            symbol,
        )

    for position in portfolio.positions:
        add_greek_limits(
            limits.greek_limits_for_position(position.position_id),
            position.underlying_symbol,
            position.position_id,
        )

    for entry in concentration.underlying_concentrations:
        if entry.share_of_defined_risk_pct is not None:
            add(
                f"{entry.underlying_symbol} defined-risk concentration"
            )

    for entry in concentration.position_concentrations:
        if entry.share_of_defined_risk_pct is not None:
            add(
                f"Position {entry.position_id} defined-risk concentration"
            )

    if limits.max_stress_loss is not None:
        for scenario in stress_scenarios:
            add(f"Stress loss: {scenario.name}")

    return RiskCheckManifest(
        expected_identities=tuple(identities),
    )


def build_portfolio_risk_report(
    portfolio: Portfolio,
    *,
    market_data: dict[str, dict],
    limits: RiskLimitConfig | None = None,
    stress_scenarios: tuple[
        StressScenario | MultiUnderlyingStressScenario, ...
    ] = (),
    valuation_date: date | None = None,
    evaluated_at: datetime | None = None,
) -> PortfolioRiskReport:
    """
    Build a consolidated quantitative portfolio risk report.

    Combines:
        - Position maximum loss and buying power.
        - Portfolio net and gross Greeks.
        - Position and underlying Greek breakdowns.
        - Underlying contract exposure.
        - Defined-risk concentration.
        - Optional multi-scenario stress testing.
        - Configurable risk-limit checks.

    The existing portfolio_greeks field references the net
    Greeks from the complete Greek breakdown.

    Each option leg is priced once during Greek evaluation.
    Gross exposure does not represent maximum loss or buying
    power. Optional gross limits evaluate absolute leg exposure
    before netting, using the pricing model's native units.

    Underlying-specific net and gross limits are optional.
    Explicit underlying configurations replace the default.
    Scoped checks retain independent underlying identities
    and contribute to the consolidated risk status.

    Position-specific net and gross limits are optional.
    Explicit position configurations replace the default.
    Position checks preserve exact position and underlying
    identities and contribute independently to overall risk.

    Gross limits are disabled by default. Portfolio-wide delta
    and gamma totals across different underlyings are native-unit
    diagnostics, not economically equivalent dollar exposures.

    Unlimited or unquantified position risk is always a hard breach.

    The optional absolute theta limit measures net portfolio
    theta in USD per calendar year. It applies symmetrically
    to positive and negative theta exposure.

    Stress losses are measured relative to current theoretical
    market value, not original trade entry cost.

    evaluated_at enables contract-aware fractional valuation.
    The timestamp is normalized to UTC and shared by portfolio
    Greeks and scenario comparison.

    The reporting date is derived from the exchange-local date
    of that timestamp.

    valuation_date retains the transitional date-only interface.
    The two valuation inputs are mutually exclusive.

    Expiration-crossing diagnostics describe hypothetical
    stress outcomes, not confirmed exercise or settlement.

    This report is analytical only. It does not authorize or
    execute orders.
    """

    if not isinstance(portfolio, Portfolio):
        raise ValueError("A valid Portfolio object is required.")

    if not isinstance(market_data, dict):
        raise FinancialMarketDataError("Market data must be a dictionary.")

    if limits is None:
        limits = RiskLimitConfig()

    if not isinstance(limits, RiskLimitConfig):
        raise ValueError("A valid RiskLimitConfig is required.")

    if (
        not isinstance(stress_scenarios, tuple)
        or any(
            not isinstance(
                scenario,
                (StressScenario, MultiUnderlyingStressScenario),
            )
            for scenario in stress_scenarios
        )
    ):
        raise ValueError(
            "Stress scenarios must be a tuple of supported scenarios."
        )

    if evaluated_at is not None:
        if valuation_date is not None:
            raise ValueError(
                "valuation_date and evaluated_at are mutually exclusive."
            )

        if (
            not isinstance(evaluated_at, datetime)
            or evaluated_at.utcoffset() is None
        ):
            raise ValueError(
                "Evaluation timestamp must include a timezone."
            )

        evaluated_at = evaluated_at.astimezone(timezone.utc)

        reporting_date = exchange_date(evaluated_at)

    else:
        if valuation_date is None:
            valuation_date = exchange_date()

        if type(valuation_date) is not date:
            raise ValueError("Valuation date must be a date.")

        reporting_date = valuation_date

    fingerprint = portfolio_fingerprint(portfolio)

    portfolio_risk = assess_portfolio_risk(portfolio)

    greek_breakdown = calculate_portfolio_greek_breakdown(
        portfolio,
        market_data=market_data,
        valuation_date=valuation_date,
        evaluated_at=evaluated_at,
    )

    if greek_breakdown.evaluated_at != evaluated_at:
        raise ValueError(
            "Greek breakdown produced an inconsistent "
            "evaluation timestamp."
        )

    if greek_breakdown.valuation_date != reporting_date:
        raise ValueError(
            "Greek breakdown produced an inconsistent "
            "valuation date."
        )

    greeks = greek_breakdown.net_greeks

    exposures = tuple(portfolio_exposure(portfolio))

    concentration = analyze_portfolio_concentration(
        portfolio,
        max_underlying_risk_pct=100.0,
        max_position_risk_pct=100.0,
    )

    scenario_comparison = None

    if stress_scenarios:
        scenario_comparison = compare_stress_scenarios(
            portfolio,
            market_data=market_data,
            scenarios=stress_scenarios,
            valuation_date=valuation_date,
            evaluated_at=evaluated_at,
        )

        if scenario_comparison.evaluated_at != evaluated_at:
            raise ValueError(
                "Scenario comparison produced an inconsistent "
                "evaluation timestamp."
            )

        if scenario_comparison.valuation_date != valuation_date:
            raise ValueError(
                "Scenario comparison produced an inconsistent "
                "valuation date."
            )

    check_manifest = _build_risk_check_manifest(
        portfolio=portfolio,
        limits=limits,
        concentration=concentration,
        stress_scenarios=stress_scenarios,
    )

    checks = []

    unlimited_positions = sum(
        risk.max_loss is None
        for risk in portfolio_risk.position_risks
    )

    if unlimited_positions:
        checks.append(
            RiskCheck(
                metric="Unlimited or unquantified position risk",
                status="BREACH",
                observed=float(unlimited_positions),
                limit=0.0,
                unit="positions",
                message=(
                    f"{unlimited_positions} position(s) have "
                    "unlimited or unquantified maximum loss."
                ),
            )
        )
    else:
        checks.append(
            RiskCheck(
                metric="Unlimited or unquantified position risk",
                status="PASS",
                observed=0.0,
                limit=0.0,
                unit="positions",
                message="All position maximum losses are quantified.",
            )
        )

    warning_pct = limits.warning_threshold_pct

    _evaluate_optional_limit(
        checks,
        metric="Total maximum loss",
        observed=portfolio_risk.total_max_loss,
        structurally_unbounded=(
            portfolio_risk.total_max_loss is None
            and portfolio_risk.unlimited_risk_positions > 0
        ),
        limit=limits.max_total_max_loss,
        unit="USD",
        warning_threshold_pct=warning_pct,
    )

    _evaluate_optional_limit(
        checks,
        metric="Total capital at risk",
        observed=portfolio_risk.total_capital_at_risk,
        structurally_unbounded=(
            portfolio_risk.total_capital_at_risk is None
            and portfolio_risk.unlimited_risk_positions > 0
        ),
        limit=limits.max_total_capital_at_risk,
        unit="USD",
        warning_threshold_pct=warning_pct,
    )

    _evaluate_optional_limit(
        checks,
        metric="Buying power requirement",
        observed=portfolio_risk.total_buying_power_requirement,
        limit=limits.max_buying_power_requirement,
        unit="USD",
        warning_threshold_pct=warning_pct,
    )

    greek_limits = (
        ("Absolute delta", greeks.delta, limits.max_abs_delta),
        ("Absolute gamma", greeks.gamma, limits.max_abs_gamma),
        ("Absolute vega", greeks.vega, limits.max_abs_vega),
        ("Absolute rho", greeks.rho, limits.max_abs_rho),
    )

    for metric, observed, limit in greek_limits:
        _evaluate_optional_limit(
            checks,
            metric=metric,
            observed=_absolute_risk_observation(observed),
            limit=limit,
            unit="absolute Greek units",
            warning_threshold_pct=warning_pct,
        )

    _evaluate_optional_limit(
        checks,
        metric="Absolute theta",
        observed=_absolute_risk_observation(greeks.theta),
        limit=limits.max_abs_theta,
        unit="USD/year",
        warning_threshold_pct=warning_pct,
    )

    _evaluate_gross_greek_limits(
        checks,
        gross_greeks=greek_breakdown.gross_greeks,
        limits=limits,
    )

    _evaluate_underlying_greek_limits(
        checks,
        portfolio=portfolio,
        greek_breakdown=greek_breakdown,
        limits=limits,
    )

    _evaluate_position_greek_limits(
        checks,
        portfolio=portfolio,
        greek_breakdown=greek_breakdown,
        limits=limits,
    )

    for entry in concentration.underlying_concentrations:
        share = entry.share_of_defined_risk_pct

        if share is None:
            continue

        checks.append(
            _evaluate_limit(
                metric=(
                    f"{entry.underlying_symbol} defined-risk "
                    "concentration"
                ),
                observed=share,
                limit=limits.max_underlying_risk_pct,
                unit="%",
                warning_threshold_pct=warning_pct,
            )
        )

    for entry in concentration.position_concentrations:
        share = entry.share_of_defined_risk_pct

        if share is None:
            continue

        checks.append(
            _evaluate_limit(
                metric=(
                    f"Position {entry.position_id} "
                    "defined-risk concentration"
                ),
                observed=share,
                limit=limits.max_position_risk_pct,
                unit="%",
                warning_threshold_pct=warning_pct,
            )
        )

    if scenario_comparison is not None:
        for entry in scenario_comparison.comparisons:
            stress_loss = (
                max(0.0, -entry.pnl_change)
                if _is_finite_number(entry.pnl_change)
                else None
            )

            _evaluate_optional_limit(
                checks,
                metric=f"Stress loss: {entry.scenario_name}",
                observed=stress_loss,
                limit=limits.max_stress_loss,
                unit="USD",
                warning_threshold_pct=warning_pct,
            )

    statuses = {check.status for check in checks}

    if "BREACH" in statuses:
        overall_status = "BREACH"
    elif "WARNING" in statuses:
        overall_status = "WARNING"
    else:
        overall_status = "PASS"

    return PortfolioRiskReport(
        valuation_date=reporting_date,
        overall_status=overall_status,
        portfolio_risk=portfolio_risk,
        portfolio_greeks=greeks,
        portfolio_exposure=exposures,
        concentration=concentration,
        scenario_comparison=scenario_comparison,
        checks=tuple(checks),
        evaluated_at=evaluated_at,
        greek_breakdown=greek_breakdown,
        check_manifest=check_manifest,
        portfolio_fingerprint=fingerprint,
    )
