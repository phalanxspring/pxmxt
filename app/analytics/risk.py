
from dataclasses import dataclass

from app.analytics.portfolio import (
    OpenPosition,
    Portfolio,
)
from app.analytics.spreads import analyze_spread
from app.analytics.numerical import (
    checked_value,
    checked_sum,
)


VERTICAL_STRATEGIES = {
    "bull_put",
    "bear_call",
    "bull_call",
    "bear_put",
}

LONG_OPTION_STRATEGIES = {
    "long_call": "call",
    "long_put": "put",
}


@dataclass(frozen=True)
class PositionRisk:
    """Risk assessment for one complete option position."""

    position_id: str
    underlying_symbol: str
    strategy: str
    risk_status: str
    max_loss: float | None
    capital_at_risk: float | None
    buying_power_requirement: float | None
    risk_notes: tuple[str, ...]


@dataclass(frozen=True)
class PortfolioRisk:
    """Aggregated risk measurements for an entire portfolio."""

    position_count: int
    defined_risk_positions: int
    unlimited_risk_positions: int
    total_max_loss: float | None
    total_capital_at_risk: float | None
    total_buying_power_requirement: float | None
    position_risks: tuple[PositionRisk, ...]


def _validate_vertical_position(
    position: OpenPosition,
) -> tuple:
    """Validate and return the long and short legs of a vertical."""

    if len(position.legs) != 2:
        raise ValueError(
            f"{position.strategy} requires exactly two option legs."
        )

    long_legs = [
        leg for leg in position.legs
        if leg.side == "long"
    ]

    short_legs = [
        leg for leg in position.legs
        if leg.side == "short"
    ]

    if len(long_legs) != 1 or len(short_legs) != 1:
        raise ValueError(
            f"{position.strategy} requires one long and one short leg."
        )

    long_leg = long_legs[0]
    short_leg = short_legs[0]

    if long_leg.option_type != short_leg.option_type:
        raise ValueError(
            "Vertical spread legs must have the same option type."
        )

    if long_leg.expiration != short_leg.expiration:
        raise ValueError(
            "Vertical spread legs must have the same expiration."
        )

    if long_leg.quantity != short_leg.quantity:
        raise ValueError(
            "Unequal leg quantities are not supported for vertical spreads."
        )

    if long_leg.multiplier != short_leg.multiplier:
        raise ValueError(
            "Vertical spread legs must have the same contract multiplier."
        )

    if long_leg.underlying_symbol != short_leg.underlying_symbol:
        raise ValueError(
            "Vertical spread legs must have the same underlying."
        )

    expected_types = {
        "bull_put": "put",
        "bear_call": "call",
        "bull_call": "call",
        "bear_put": "put",
    }

    if position.strategy not in expected_types:
        raise ValueError(
            f"Unsupported vertical strategy: {position.strategy}"
        )

    if long_leg.option_type != expected_types[position.strategy]:
        raise ValueError(
            f"Invalid option type for {position.strategy} spread."
        )

    # Enforce correct strike ordering for each strategy.
    if position.strategy in ("bull_put", "bull_call"):
        if long_leg.strike >= short_leg.strike:
            raise ValueError(
                f"{position.strategy} requires the long strike "
                "to be below the short strike."
            )

    elif position.strategy in ("bear_call", "bear_put"):
        if long_leg.strike <= short_leg.strike:
            raise ValueError(
                f"{position.strategy} requires the long strike "
                "to be above the short strike."
            )

    return long_leg, short_leg


def assess_position_risk(
    position: OpenPosition,
) -> PositionRisk:
    """
    Calculate theoretical maximum loss and capital requirements.

    Supported structures:

        long_call
        long_put
        short_put
        short_call
        bull_put
        bear_call
        bull_call
        bear_put

    Premiums are assumed to be per share.

    Commissions, slippage, assignment costs, and broker-specific
    margin requirements are not included.
    """

    strategy = position.strategy.strip().lower()

    notes = []

    # ---------------------------------------------------------
    # Long calls and puts
    # ---------------------------------------------------------

    if strategy in LONG_OPTION_STRATEGIES:
        if len(position.legs) != 1:
            raise ValueError(
                f"{strategy} requires exactly one option leg."
            )

        leg = position.legs[0]

        if leg.side != "long":
            raise ValueError(
                f"{strategy} requires a long option leg."
            )

        if leg.option_type != LONG_OPTION_STRATEGIES[strategy]:
            raise ValueError(
                f"Invalid option type for {strategy}."
            )

        maximum_loss = checked_value(
            lambda: (
                leg.entry_price
                * leg.quantity
                * leg.multiplier
            ),
            "long option maximum loss",
        )

        notes.append(
            "Maximum loss is limited to the premium paid."
        )

        return PositionRisk(
            position_id=position.position_id,
            underlying_symbol=position.underlying_symbol,
            strategy=strategy,
            risk_status="defined",
            max_loss=maximum_loss,
            capital_at_risk=maximum_loss,
            buying_power_requirement=maximum_loss,
            risk_notes=tuple(notes),
        )

    # ---------------------------------------------------------
    # Uncovered short put
    # ---------------------------------------------------------

    if strategy == "short_put":
        if len(position.legs) != 1:
            raise ValueError(
                "short_put requires exactly one option leg."
            )

        leg = position.legs[0]

        if leg.side != "short" or leg.option_type != "put":
            raise ValueError(
                "short_put requires one short put option."
            )

        contracts = leg.quantity * leg.multiplier

        maximum_loss = max(
            0.0,
            checked_value(
                lambda: (
                    leg.strike - leg.entry_price
                ) * contracts,
                "short put maximum loss",
            ),
        )

        buying_power = checked_value(
            lambda: leg.strike * contracts,
            "short put buying power",
        )

        notes.append(
            "Maximum theoretical loss assumes the underlying "
            "falls to zero."
        )

        notes.append(
            "Buying power uses a conservative cash-secured "
            "put estimate."
        )

        notes.append(
            "Assignment may require purchasing the underlying shares."
        )

        return PositionRisk(
            position_id=position.position_id,
            underlying_symbol=position.underlying_symbol,
            strategy=strategy,
            risk_status="defined",
            max_loss=maximum_loss,
            capital_at_risk=maximum_loss,
            buying_power_requirement=buying_power,
            risk_notes=tuple(notes),
        )

    # ---------------------------------------------------------
    # Uncovered short call
    # ---------------------------------------------------------

    if strategy == "short_call":
        if len(position.legs) != 1:
            raise ValueError(
                "short_call requires exactly one option leg."
            )

        leg = position.legs[0]

        if leg.side != "short" or leg.option_type != "call":
            raise ValueError(
                "short_call requires one short call option."
            )

        notes.append(
            "Theoretical maximum loss is unlimited."
        )

        notes.append(
            "Broker buying-power requirements depend on margin rules."
        )

        notes.append(
            "Assignment can create a short stock position."
        )

        return PositionRisk(
            position_id=position.position_id,
            underlying_symbol=position.underlying_symbol,
            strategy=strategy,
            risk_status="unlimited",
            max_loss=None,
            capital_at_risk=None,
            buying_power_requirement=None,
            risk_notes=tuple(notes),
        )

    # ---------------------------------------------------------
    # Defined-risk vertical spreads
    # ---------------------------------------------------------

    if strategy in VERTICAL_STRATEGIES:
        long_leg, short_leg = _validate_vertical_position(
            position
        )

        analysis = analyze_spread(
            strategy=strategy,
            long_strike=long_leg.strike,
            short_strike=short_leg.strike,
            long_premium=long_leg.entry_price,
            short_premium=short_leg.entry_price,
            quantity=long_leg.quantity,
            multiplier=long_leg.multiplier,
        )

        maximum_loss = analysis.max_loss

        notes.append(
            "Maximum loss is calculated from the complete spread."
        )

        notes.append(
            "Buying power uses the defined maximum loss "
            "as a conservative estimate."
        )

        notes.append(
            "Actual broker requirements may differ."
        )

        return PositionRisk(
            position_id=position.position_id,
            underlying_symbol=position.underlying_symbol,
            strategy=strategy,
            risk_status="defined",
            max_loss=maximum_loss,
            capital_at_risk=maximum_loss,
            buying_power_requirement=maximum_loss,
            risk_notes=tuple(notes),
        )

    raise ValueError(
        f"Unsupported risk strategy: {position.strategy}"
    )


def assess_portfolio_risk(
    portfolio: Portfolio,
) -> PortfolioRisk:
    """
    Aggregate risk measurements across all portfolio positions.

    If any position has unlimited or unquantified risk, the
    corresponding portfolio total is reported as None.

    Totals are conservative sums of individual position risks.
    They do not represent scenario-based portfolio maximum loss.
    """

    position_risks = tuple(
        assess_position_risk(position)
        for position in portfolio.positions
    )

    defined_count = sum(
        risk.risk_status == "defined"
        for risk in position_risks
    )

    unlimited_count = sum(
        risk.risk_status == "unlimited"
        for risk in position_risks
    )

    def aggregate(attribute: str) -> float | None:
        values = [
            getattr(risk, attribute)
            for risk in position_risks
        ]

        if any(value is None for value in values):
            return None

        return checked_sum(
            values,
            f"portfolio {attribute}",
        )

    return PortfolioRisk(
        position_count=len(position_risks),
        defined_risk_positions=defined_count,
        unlimited_risk_positions=unlimited_count,
        total_max_loss=aggregate("max_loss"),
        total_capital_at_risk=aggregate("capital_at_risk"),
        total_buying_power_requirement=aggregate(
            "buying_power_requirement"
        ),
        position_risks=position_risks,
    )
