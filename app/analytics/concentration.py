
from dataclasses import dataclass
from math import isfinite

from app.analytics.portfolio import Portfolio
from app.analytics.risk import assess_portfolio_risk
from app.analytics.exceptions import FinancialNumericalError
from app.analytics.numerical import checked_value


@dataclass(frozen=True)
class PositionConcentration:
    """Defined-risk concentration for an individual position."""

    position_id: str
    underlying_symbol: str
    strategy: str
    max_loss: float | None
    share_of_defined_risk_pct: float | None


@dataclass(frozen=True)
class UnderlyingConcentration:
    """Aggregated defined-risk concentration for one underlying."""

    underlying_symbol: str
    position_count: int
    defined_risk_position_count: int
    unquantified_position_count: int
    defined_max_loss: float
    share_of_defined_risk_pct: float | None


@dataclass(frozen=True)
class PortfolioConcentration:
    """Portfolio-wide concentration analysis."""

    position_count: int
    underlying_count: int
    defined_risk_total: float
    defined_risk_position_count: int
    unquantified_position_count: int
    risk_distribution_complete: bool
    underlying_concentrations: tuple[
        UnderlyingConcentration, ...
    ]
    position_concentrations: tuple[
        PositionConcentration, ...
    ]
    warnings: tuple[str, ...]


def analyze_portfolio_concentration(
    portfolio: Portfolio,
    *,
    max_underlying_risk_pct: float = 35.0,
    max_position_risk_pct: float = 25.0,
) -> PortfolioConcentration:
    """
    Analyze portfolio concentration using position maximum losses.

    Concentration percentages use the total of all quantifiable
    position maximum losses as their denominator.

    Positions with unquantified maximum losses are excluded
    from that denominator. Therefore, percentages represent
    shares of defined risk, not necessarily total portfolio risk.

    Risk distribution is complete only when every position
    has a quantifiable maximum loss.

    This analysis does not account for correlations, hedging
    benefits, or scenario-based portfolio offsets.
    """

    if not isinstance(portfolio, Portfolio):
        raise ValueError("A valid Portfolio object is required.")

    for name, value in (
        ("Maximum underlying risk percentage",
         max_underlying_risk_pct),
        ("Maximum position risk percentage",
         max_position_risk_pct),
    ):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not isfinite(value)
            or not 0.0 <= value <= 100.0
        ):
            raise ValueError(
                f"{name} must be between 0 and 100."
            )

    portfolio_risk = assess_portfolio_risk(portfolio)

    risk_by_underlying = {}
    position_entries = []

    defined_risk_total = 0.0
    defined_risk_position_count = 0
    unquantified_position_count = 0

    for risk in portfolio_risk.position_risks:
        symbol = risk.underlying_symbol

        if symbol not in risk_by_underlying:
            risk_by_underlying[symbol] = {
                "position_count": 0,
                "defined_risk_position_count": 0,
                "unquantified_position_count": 0,
                "defined_max_loss": 0.0,
            }

        underlying = risk_by_underlying[symbol]
        underlying["position_count"] += 1

        if risk.max_loss is None:
            unquantified_position_count += 1
            underlying["unquantified_position_count"] += 1

            position_entries.append(
                PositionConcentration(
                    position_id=risk.position_id,
                    underlying_symbol=symbol,
                    strategy=risk.strategy,
                    max_loss=None,
                    share_of_defined_risk_pct=None,
                )
            )
            continue

        if (
            isinstance(risk.max_loss, bool)
            or not isinstance(risk.max_loss, (int, float))
        ):
            raise ValueError(
                f"Invalid maximum loss type for position "
                f"{risk.position_id}."
            )

        max_loss = checked_value(
            lambda: float(risk.max_loss),
            "position maximum loss",
        )

        if max_loss < 0.0:
            raise FinancialNumericalError(
                "Negative position maximum loss."
            )

        defined_risk_total = checked_value(
            lambda: defined_risk_total + max_loss,
            "defined portfolio risk total",
        )
        defined_risk_position_count += 1

        underlying["defined_risk_position_count"] += 1
        underlying["defined_max_loss"] = checked_value(
            lambda: underlying["defined_max_loss"] + max_loss,
            "defined underlying risk total",
        )

        position_entries.append(
            PositionConcentration(
                position_id=risk.position_id,
                underlying_symbol=symbol,
                strategy=risk.strategy,
                max_loss=max_loss,
                share_of_defined_risk_pct=None,
            )
        )

    underlying_entries = []

    for symbol, values in risk_by_underlying.items():
        if defined_risk_total > 0.0:
            share = checked_value(
                lambda: (
                    values["defined_max_loss"]
                    / defined_risk_total
                ) * 100.0,
                "underlying concentration percentage",
            )
        else:
            share = None

        underlying_entries.append(
            UnderlyingConcentration(
                underlying_symbol=symbol,
                position_count=values["position_count"],
                defined_risk_position_count=(
                    values["defined_risk_position_count"]
                ),
                unquantified_position_count=(
                    values["unquantified_position_count"]
                ),
                defined_max_loss=values["defined_max_loss"],
                share_of_defined_risk_pct=share,
            )
        )

    ranked_underlyings = tuple(
        sorted(
            underlying_entries,
            key=lambda entry: (
                -entry.defined_max_loss,
                entry.underlying_symbol,
            ),
        )
    )

    if defined_risk_total > 0.0:
        ranked_positions = tuple(
            PositionConcentration(
                position_id=entry.position_id,
                underlying_symbol=entry.underlying_symbol,
                strategy=entry.strategy,
                max_loss=entry.max_loss,
                share_of_defined_risk_pct=(
                    checked_value(
                        lambda: (
                            entry.max_loss
                            / defined_risk_total
                            * 100.0
                        ),
                        "position concentration percentage",
                    )
                    if entry.max_loss is not None
                    else None
                ),
            )
            for entry in position_entries
        )
    else:
        ranked_positions = tuple(position_entries)

    ranked_positions = tuple(
        sorted(
            ranked_positions,
            key=lambda entry: (
                entry.max_loss is None,
                -(entry.max_loss or 0.0),
                entry.position_id,
            ),
        )
    )

    warnings = []

    if unquantified_position_count:
        warnings.append(
            f"{unquantified_position_count} position(s) have "
            "unquantified maximum loss. Concentration percentages "
            "exclude these positions and do not represent "
            "complete portfolio risk."
        )

    for entry in ranked_underlyings:
        share = entry.share_of_defined_risk_pct

        if (
            share is not None
            and share > max_underlying_risk_pct
        ):
            warnings.append(
                f"{entry.underlying_symbol} represents "
                f"{share:.2f}% of defined portfolio risk, "
                f"exceeding the {max_underlying_risk_pct:.2f}% "
                "underlying concentration limit."
            )

    for entry in ranked_positions:
        share = entry.share_of_defined_risk_pct

        if (
            share is not None
            and share > max_position_risk_pct
        ):
            warnings.append(
                f"Position {entry.position_id} represents "
                f"{share:.2f}% of defined portfolio risk, "
                f"exceeding the {max_position_risk_pct:.2f}% "
                "individual position concentration limit."
            )

    return PortfolioConcentration(
        position_count=portfolio_risk.position_count,
        underlying_count=len(ranked_underlyings),
        defined_risk_total=defined_risk_total,
        defined_risk_position_count=defined_risk_position_count,
        unquantified_position_count=unquantified_position_count,
        risk_distribution_complete=(
            unquantified_position_count == 0
        ),
        underlying_concentrations=ranked_underlyings,
        position_concentrations=ranked_positions,
        warnings=tuple(warnings),
    )
