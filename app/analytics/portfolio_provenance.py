"""Deterministic provenance for portfolio holdings."""

from hashlib import sha256
import json
import re

from app.analytics.portfolio import OptionLeg, Portfolio


PORTFOLIO_PROVENANCE_VERSION = 1


def _leg_payload(leg: OptionLeg) -> dict:
    """Represent holdings and contract terms without market observations."""
    return {
        "underlying_symbol": leg.underlying_symbol,
        "option_type": leg.option_type,
        "side": leg.side,
        "strike": float(leg.strike),
        "expiration": leg.expiration.isoformat(),
        "quantity": leg.quantity,
        "multiplier": leg.multiplier,
        "entry_price": (
            0.0 if leg.entry_price == 0
            else float(leg.entry_price)
        ),
        "contract": (
            None
            if leg.contract is None
            else leg.contract.model_dump(mode="json")
        ),
    }


def portfolio_fingerprint(portfolio: Portfolio) -> str:
    """Return a versioned fingerprint of normalized portfolio holdings."""
    if not isinstance(portfolio, Portfolio):
        raise TypeError("Portfolio must be a Portfolio object.")

    payload = {
        "version": PORTFOLIO_PROVENANCE_VERSION,
        "positions": [
            {
                "position_id": position.position_id,
                "strategy": position.strategy,
                "legs": [
                    _leg_payload(leg)
                    for leg in position.legs
                ],
            }
            for position in sorted(
                portfolio.positions,
                key=lambda position: position.position_id,
            )
        ],
    }

    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")

    return (
        f"v{PORTFOLIO_PROVENANCE_VERSION}:"
        f"{sha256(encoded).hexdigest()}"
    )


def validate_portfolio_fingerprint(
    value: str | None,
) -> None:
    """Validate optional portfolio provenance.

    None represents unavailable provenance, not verified
    holdings identity.
    """

    if value is None:
        return

    if not isinstance(value, str):
        raise TypeError(
            "Portfolio fingerprint must be a string."
        )

    pattern = (
        rf"v{PORTFOLIO_PROVENANCE_VERSION}:"
        r"[0-9a-f]{64}"
    )

    if re.fullmatch(pattern, value) is None:
        raise ValueError(
            "Invalid or unsupported portfolio fingerprint."
        )
