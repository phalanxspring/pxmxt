"""Normalize timestamped Schwab underlying prices."""

from math import isfinite
from typing import Any

from app.data.providers.schwab_metadata import (
    _optional_boolean,
    _optional_text,
    _optional_timestamp,
)
from app.data.underlying_price import (
    UnderlyingPriceBasis,
    UnderlyingPriceObservation,
)


def _positive_price(value: Any) -> float | None:
    """Validate a positive market price without coercion."""

    if isinstance(value, bool):
        return None

    if not isinstance(value, (int, float)):
        return None

    try:
        price = float(value)

    except (ValueError, OverflowError):
        return None

    if not isfinite(price) or price <= 0:
        return None

    return price


def normalize_underlying_observations(
    payload: dict[str, Any],
    *,
    expected_symbol: str,
) -> tuple[UnderlyingPriceObservation, ...]:
    """Extract independently timestamped price observations.

    Midpoint and last-trade observations are preserved
    separately.

    Freshness and selection decisions belong to the
    market-data quality policy, not the provider adapter.

    The top-level underlyingPrice is deliberately not
    assigned an inferred observation timestamp.
    """

    if not isinstance(payload, dict):
        raise ValueError(
            "Schwab chain payload must be a dictionary."
        )

    symbol = _optional_text(expected_symbol)

    if symbol is None:
        raise ValueError(
            "Expected underlying symbol cannot be empty."
        )

    payload_symbol = _optional_text(
        payload.get("symbol")
    )

    if payload_symbol != symbol:
        return ()

    underlying = payload.get("underlying")

    if not isinstance(underlying, dict):
        return ()

    underlying_symbol = _optional_text(
        underlying.get("symbol")
    )

    if underlying_symbol != symbol:
        return ()

    is_delayed = _optional_boolean(
        underlying.get("delayed")
    )

    observations: list[
        UnderlyingPriceObservation
    ] = []

    # Bid-ask midpoint observation.

    bid = _positive_price(
        underlying.get("bid")
    )

    ask = _positive_price(
        underlying.get("ask")
    )

    bid_timestamp = _optional_timestamp(
        underlying.get("bidTime")
    )

    ask_timestamp = _optional_timestamp(
        underlying.get("askTime")
    )

    if (
        bid is not None
        and ask is not None
        and bid <= ask
        and bid_timestamp is not None
        and ask_timestamp is not None
    ):
        # Both sides must be independently timestamped.
        # The older side determines midpoint freshness.
        quote_timestamp = min(
            bid_timestamp,
            ask_timestamp,
        )

        midpoint = bid + (ask - bid) / 2

        observations.append(
            UnderlyingPriceObservation(
                symbol=symbol,
                price=midpoint,
                observed_at=quote_timestamp,
                basis=(
                    UnderlyingPriceBasis.BID_ASK_MIDPOINT
                ),
                source="schwab",
                is_delayed=is_delayed,
            )
        )

    # Last-trade observation.

    last = _positive_price(
        underlying.get("last")
    )

    trade_timestamp = _optional_timestamp(
        underlying.get("tradeTime")
    )

    if (
        last is not None
        and trade_timestamp is not None
    ):
        observations.append(
            UnderlyingPriceObservation(
                symbol=symbol,
                price=last,
                observed_at=trade_timestamp,
                basis=UnderlyingPriceBasis.LAST_TRADE,
                source="schwab",
                is_delayed=is_delayed,
            )
        )

    return tuple(observations)
