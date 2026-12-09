"""Shared financial market-data validation."""

from math import isfinite

from app.analytics.exceptions import FinancialMarketDataError


def _finite_numeric(value: object) -> bool:
    """Reject booleans, invalid types and nonfinite numbers."""

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
    ):
        return False

    try:
        return isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def validate_market_data(
    data: object,
    key: str,
) -> tuple[float, float, float, float]:
    """Validate inputs without changing valid numeric values."""

    if not isinstance(data, dict):
        raise FinancialMarketDataError(
            f"Invalid market data for option leg: {key}"
        )

    try:
        spot = data["spot"]
        volatility = data["volatility"]
    except KeyError as exc:
        raise FinancialMarketDataError(
            f"Missing market data for option leg: {key}"
        ) from exc

    risk_free_rate = data.get("risk_free_rate", 0.0)
    dividend_yield = data.get("dividend_yield", 0.0)

    values = (
        ("spot", spot),
        ("volatility", volatility),
        ("risk_free_rate", risk_free_rate),
        ("dividend_yield", dividend_yield),
    )

    for name, value in values:
        if not _finite_numeric(value):
            raise FinancialMarketDataError(
                f"Market data must contain finite numeric values: "
                f"{key} ({name})"
            )

    if spot <= 0 or volatility <= 0:
        raise FinancialMarketDataError(
            f"Spot and volatility must be positive: {key}"
        )

    return spot, volatility, risk_free_rate, dividend_yield
