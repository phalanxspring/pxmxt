"""Independent portfolio expiration assessment regression."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from app.analytics.portfolio import OptionLeg, Portfolio
from app.analytics.portfolio_expiration import (
    ExpirationStatus,
    ExpirationThresholds,
    assess_portfolio_expiration,
)
from app.data.product_policy import ProductPolicyError
from app.expiration_time import ExpirationTimeError
from app.market_calendar import MarketCalendarError

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    EXPIRATION,
    STRATEGIES,
    make_portfolio,
)


STATUS = ExpirationStatus
EASTERN = ZoneInfo("America/New_York")

BOUNDARIES = (
    (-172800.0, STATUS.ACTIVE),
    (-86400.000001, STATUS.ACTIVE),
    (-86400.0, STATUS.APPROACHING_EXPIRATION),
    (-7200.0, STATUS.APPROACHING_EXPIRATION),
    (-3600.000001, STATUS.APPROACHING_EXPIRATION),
    (-3600.0, STATUS.IMMINENT_EXPIRATION),
    (-300.0, STATUS.IMMINENT_EXPIRATION),
    (-0.000001, STATUS.IMMINENT_EXPIRATION),
    (0.0, STATUS.RECONCILIATION_REQUIRED),
    (0.000001, STATUS.RECONCILIATION_REQUIRED),
    (86400.0, STATUS.RECONCILIATION_REQUIRED),
)


def evaluate(portfolio, instant=CUTOFF, **kwargs):
    return assess_portfolio_expiration(
        portfolio,
        evaluated_at=instant,
        **kwargs,
    )


def assert_uniform_status(result, portfolio, expected):
    assert result.status is expected

    assert result.position_count == len(
        portfolio.positions
    )

    assert result.leg_count == sum(
        len(position.legs)
        for position in portfolio.positions
    )

    for assessed, original in zip(
        result.positions,
        portfolio.positions,
        strict=True,
    ):
        assert assessed.position_id == original.position_id
        assert (
            assessed.underlying_symbol
            == original.underlying_symbol
        )

        assert assessed.status is expected
        assert assessed.leg_count == len(original.legs)

        for index, leg in enumerate(assessed.legs):
            assert leg.leg_index == index
            assert leg.status is expected
            assert leg.evaluated_at == result.evaluated_at


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize(
    ("offset", "expected"),
    BOUNDARIES,
)
def test_strategy_cutoff_boundaries(strategy, offset, expected):
    portfolio, _ = make_portfolio(strategy)

    instant = CUTOFF + timedelta(seconds=offset)

    result = evaluate(portfolio, instant)

    assert_uniform_status(result, portfolio, expected)
    assert result.evaluated_at == instant

    for position in result.positions:
        for leg in position.legs:
            assert leg.valuation_expiry_at == CUTOFF

            assert leg.remaining_seconds == max(
                0.0,
                (CUTOFF - instant).total_seconds(),
            )

    assert result.reconciliation_leg_count == (
        result.leg_count
        if expected is STATUS.RECONCILIATION_REQUIRED
        else 0
    )

    assert result.unavailable_leg_count == 0


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("dte", range(8))
def test_zero_to_seven_calendar_dte(strategy, dte):
    portfolio, _ = make_portfolio(strategy)

    instant = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    result = evaluate(portfolio, instant)

    expected = (
        STATUS.IMMINENT_EXPIRATION
        if dte == 0
        else STATUS.ACTIVE
    )

    assert_uniform_status(result, portfolio, expected)

    assert result.minimum_known_remaining_seconds == (
        dte * 86400 + 1800
    )

    assert (
        EXPIRATION
        - instant.astimezone(EASTERN).date()
    ).days == dte


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("dte", (14, 30, 60, 365))
def test_longer_durations(strategy, dte):
    portfolio, _ = make_portfolio(strategy)

    instant = CUTOFF - timedelta(days=dte)

    result = evaluate(portfolio, instant)

    assert_uniform_status(
        result,
        portfolio,
        STATUS.ACTIVE,
    )

    assert result.minimum_known_remaining_seconds == (
        dte * 86400
    )


@pytest.mark.parametrize(
    ("expiration", "expected_cutoff"),
    (
        (
            date(2026, 11, 27),
            datetime(
                2026, 11, 27, 18,
                tzinfo=timezone.utc,
            ),
        ),
        (
            date(2026, 7, 2),
            datetime(
                2026, 7, 2, 20,
                tzinfo=timezone.utc,
            ),
        ),
        (
            date(2026, 12, 11),
            datetime(
                2026, 12, 11, 21,
                tzinfo=timezone.utc,
            ),
        ),
    ),
)
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_exchange_session_cutoffs(
    strategy,
    expiration,
    expected_cutoff,
):
    portfolio, _ = make_portfolio(
        strategy,
        expiration=expiration,
    )

    before = evaluate(
        portfolio,
        expected_cutoff - timedelta(microseconds=1),
    )

    at_cutoff = evaluate(
        portfolio,
        expected_cutoff,
    )

    assert_uniform_status(
        before,
        portfolio,
        STATUS.IMMINENT_EXPIRATION,
    )

    assert_uniform_status(
        at_cutoff,
        portfolio,
        STATUS.RECONCILIATION_REQUIRED,
    )

    for position in before.positions:
        for leg in position.legs:
            assert (
                leg.valuation_expiry_at
                == expected_cutoff
            )

            assert leg.remaining_seconds == 0.000001


@pytest.mark.parametrize(
    "expiration",
    (
        date(2026, 12, 25),
        date(2026, 11, 26),
        date(2026, 12, 12),
    ),
)
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_closed_expiration_sessions(strategy, expiration):
    portfolio, _ = make_portfolio(
        strategy,
        expiration=expiration,
    )

    result = evaluate(portfolio)

    assert_uniform_status(
        result,
        portfolio,
        STATUS.TIMING_UNAVAILABLE,
    )

    assert result.unavailable_leg_count == result.leg_count
    assert result.reconciliation_leg_count == 0

    for position in result.positions:
        for leg in position.legs:
            assert leg.remaining_seconds is None
            assert leg.valuation_expiry_at is None
            assert leg.diagnostic


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_missing_contract_metadata(strategy):
    portfolio, _ = make_portfolio(strategy)

    legacy = Portfolio(
        positions=tuple(
            replace(
                position,
                legs=tuple(
                    replace(leg, contract=None)
                    for leg in position.legs
                ),
            )
            for position in portfolio.positions
        )
    )

    with patch.object(
        OptionLeg,
        "resolve_timing",
        side_effect=AssertionError(
            "Legacy leg must not enter resolver."
        ),
    ):
        result = evaluate(legacy)

    assert_uniform_status(
        result,
        legacy,
        STATUS.TIMING_UNAVAILABLE,
    )

    assert result.unavailable_leg_count == result.leg_count

    for position in result.positions:
        for leg in position.legs:
            assert leg.diagnostic == (
                "Contract metadata unavailable."
            )


@pytest.mark.parametrize(
    ("error_type", "diagnostic"),
    (
        (
            ProductPolicyError,
            "Contract is outside the supported "
            "expiration model.",
        ),
        (
            ExpirationTimeError,
            "Contract expiration timing could not "
            "be resolved.",
        ),
        (
            MarketCalendarError,
            "Market calendar unavailable.",
        ),
    ),
)
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_expected_failure_isolation(
    strategy,
    error_type,
    diagnostic,
):
    portfolio, _ = make_portfolio(strategy)

    with patch.object(
        OptionLeg,
        "resolve_timing",
        side_effect=error_type("Internal diagnostic"),
    ):
        result = evaluate(portfolio)

    assert_uniform_status(
        result,
        portfolio,
        STATUS.TIMING_UNAVAILABLE,
    )

    for position in result.positions:
        for leg in position.legs:
            assert leg.diagnostic == diagnostic
            assert leg.remaining_seconds is None
            assert leg.valuation_expiry_at is None


@pytest.mark.parametrize(
    "error_type",
    (RuntimeError, TypeError, AttributeError, ValueError),
)
def test_unexpected_failure_propagates(error_type):
    portfolio, _ = make_portfolio("long_call")

    with patch.object(
        OptionLeg,
        "resolve_timing",
        side_effect=error_type("Unexpected error"),
    ):
        with pytest.raises(
            error_type,
            match="Unexpected error",
        ):
            evaluate(portfolio)


@pytest.mark.parametrize(
    ("warning", "critical", "remaining", "expected"),
    (
        (0, 0, 1, STATUS.ACTIVE),
        (0, 0, 0, STATUS.RECONCILIATION_REQUIRED),
        (60, 10, 61, STATUS.ACTIVE),
        (60, 10, 60, STATUS.APPROACHING_EXPIRATION),
        (60, 10, 30, STATUS.APPROACHING_EXPIRATION),
        (60, 10, 10, STATUS.IMMINENT_EXPIRATION),
        (60, 10, 1, STATUS.IMMINENT_EXPIRATION),
        (60, 60, 60, STATUS.IMMINENT_EXPIRATION),
    ),
)
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_custom_thresholds(
    strategy,
    warning,
    critical,
    remaining,
    expected,
):
    portfolio, _ = make_portfolio(strategy)

    result = evaluate(
        portfolio,
        CUTOFF - timedelta(seconds=remaining),
        thresholds=ExpirationThresholds(
            warning_seconds=warning,
            critical_seconds=critical,
        ),
    )

    assert_uniform_status(result, portfolio, expected)


def test_mixed_expiration_portfolio():
    expired, _ = make_portfolio("short_put")

    active, _ = make_portfolio(
        "long_call",
        expiration=date(2026, 12, 18),
    )

    legacy = replace(
        expired.positions[0],
        position_id="LEGACY",
        legs=tuple(
            replace(leg, contract=None)
            for leg in expired.positions[0].legs
        ),
    )

    portfolio = Portfolio(
        positions=(
            active.positions[0],
            legacy,
            expired.positions[0],
        )
    )

    original_positions = portfolio.positions

    result = evaluate(portfolio)

    assert result.position_count == 3
    assert result.leg_count == 3

    assert tuple(
        position.status
        for position in result.positions
    ) == (
        STATUS.ACTIVE,
        STATUS.TIMING_UNAVAILABLE,
        STATUS.RECONCILIATION_REQUIRED,
    )

    assert result.status is STATUS.RECONCILIATION_REQUIRED
    assert result.reconciliation_position_count == 1
    assert result.unavailable_position_count == 1
    assert result.minimum_known_remaining_seconds == 0

    assert portfolio.positions is original_positions


def test_partially_expired_position():
    first, _ = make_portfolio("long_call")

    second, _ = make_portfolio(
        "short_call",
        expiration=date(2026, 12, 18),
    )

    position = replace(
        first.positions[0],
        legs=(
            first.positions[0].legs[0],
            second.positions[0].legs[0],
        ),
    )

    portfolio = Portfolio(positions=(position,))

    result = evaluate(portfolio)

    assert result.leg_count == 2
    assert result.reconciliation_leg_count == 1

    assert tuple(
        leg.status
        for leg in result.positions[0].legs
    ) == (
        STATUS.RECONCILIATION_REQUIRED,
        STATUS.ACTIVE,
    )


def test_single_leg_failure_preserves_other_leg():
    portfolio, _ = make_portfolio("bull_put")

    original_resolver = OptionLeg.resolve_timing
    first_leg = portfolio.positions[0].legs[0]

    def resolve(leg, *, evaluated_at):
        if leg is first_leg:
            raise MarketCalendarError("Unavailable")

        return original_resolver(
            leg,
            evaluated_at=evaluated_at,
        )

    with patch.object(
        OptionLeg,
        "resolve_timing",
        new=resolve,
    ):
        result = evaluate(portfolio)

    assert result.leg_count == 2
    assert result.unavailable_leg_count == 1
    assert result.reconciliation_leg_count == 1

    assert tuple(
        leg.status
        for leg in result.positions[0].legs
    ) == (
        STATUS.TIMING_UNAVAILABLE,
        STATUS.RECONCILIATION_REQUIRED,
    )


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_one_resolver_call_per_leg(strategy):
    portfolio, _ = make_portfolio(strategy)

    original = OptionLeg.resolve_timing
    calls = []

    def resolve(leg, *, evaluated_at):
        calls.append((leg, evaluated_at))

        return original(
            leg,
            evaluated_at=evaluated_at,
        )

    with patch.object(
        OptionLeg,
        "resolve_timing",
        new=resolve,
    ):
        result = evaluate(portfolio)

    assert len(calls) == result.leg_count

    assert all(
        instant == CUTOFF
        for _, instant in calls
    )


@pytest.mark.parametrize(
    "zone",
    (
        "Pacific/Honolulu",
        "America/New_York",
        "Europe/London",
        "Asia/Tokyo",
    ),
)
def test_timezone_equivalence(zone):
    portfolio, _ = make_portfolio("long_call")

    expected = evaluate(portfolio)

    result = evaluate(
        portfolio,
        CUTOFF.astimezone(ZoneInfo(zone)),
    )

    assert result == expected
    assert result.evaluated_at.tzinfo is timezone.utc


@pytest.mark.parametrize(
    "instant",
    (None, "2026-12-11", CUTOFF.replace(tzinfo=None)),
)
def test_invalid_timestamp(instant):
    portfolio, _ = make_portfolio("long_call")

    with pytest.raises(ValueError):
        evaluate(portfolio, instant)


@pytest.mark.parametrize(
    "portfolio",
    (None, [], (), {}),
)
def test_invalid_portfolio(portfolio):
    with pytest.raises(TypeError):
        evaluate(portfolio)


@pytest.mark.parametrize(
    "thresholds",
    (True, 60, {}, "default"),
)
def test_invalid_threshold_configuration(thresholds):
    portfolio, _ = make_portfolio("long_call")

    with pytest.raises(TypeError):
        evaluate(portfolio, thresholds=thresholds)


def test_resolver_timestamp_mismatch():
    portfolio, _ = make_portfolio("long_call")

    leg = portfolio.positions[0].legs[0]

    timing = leg.resolve_timing(
        evaluated_at=CUTOFF - timedelta(seconds=1)
    )

    with patch.object(
        OptionLeg,
        "resolve_timing",
        return_value=timing,
    ):
        with pytest.raises(
            ValueError,
            match="timestamp mismatch",
        ):
            evaluate(portfolio)


def test_empty_portfolio():
    with patch.object(
        OptionLeg,
        "resolve_timing",
        side_effect=AssertionError(
            "Empty portfolio must not resolve timing."
        ),
    ):
        result = evaluate(Portfolio(positions=()))

    assert result.status is STATUS.ACTIVE
    assert result.position_count == 0
    assert result.leg_count == 0
    assert result.minimum_known_remaining_seconds is None
