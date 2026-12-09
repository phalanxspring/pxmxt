"""Checked financial arithmetic without changing valid results."""

from math import isfinite

from app.analytics.exceptions import FinancialNumericalError


def checked_value(operation, description: str):
    """Evaluate arithmetic and require a finite numeric result."""

    try:
        value = operation()

        if not isfinite(value):
            raise FinancialNumericalError(
                f"Nonfinite {description}."
            )

        return value

    except (
        OverflowError,
        ZeroDivisionError,
        FloatingPointError,
    ) as exc:
        raise FinancialNumericalError(
            f"Numerical failure in {description}."
        ) from exc


def checked_sum(values, description: str):
    """Preserve native Python summation and validate its result."""

    def validated_values():
        for value in values:
            yield checked_value(
                lambda: value,
                description,
            )

    return checked_value(
        lambda: sum(validated_values()),
        description,
    )
