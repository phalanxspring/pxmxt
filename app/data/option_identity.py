"""Provider-independent OCC/OSI option identity parsing."""

import re

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal


class OptionIdentityError(ValueError):
    """Raised when an option identifier cannot be decoded."""


@dataclass(frozen=True)
class OptionIdentity:
    """Identity encoded in a fixed-width option identifier."""

    root: str
    expiration: date
    option_type: Literal["call", "put"]
    strike_millis: int

    @property
    def strike(self) -> Decimal:
        """Return the exact encoded strike price."""

        return Decimal(self.strike_millis) / Decimal(1000)


_OSI_PATTERN = re.compile(
    r"(?P<root>[A-Z0-9]{1,6} *)"
    r"(?P<expiration>[0-9]{6})"
    r"(?P<right>[CP])"
    r"(?P<strike>[0-9]{8})",
    flags=re.ASCII,
)


def parse_option_symbol(symbol: str) -> OptionIdentity:
    """Decode a fixed-width, 21-character OCC/OSI identifier.

    The supported expiration-year range is 2000 through 2099.

    Identifiers must contain a six-character,
    right-padded root field followed by the encoded
    expiration, option type, and strike.

    Malformed identifiers are rejected rather than repaired.
    """

    if not isinstance(symbol, str):
        raise OptionIdentityError(
            "Option symbol must be a string."
        )

    if len(symbol) != 21:
        raise OptionIdentityError(
            "Option symbol must contain exactly 21 characters."
        )

    match = _OSI_PATTERN.fullmatch(symbol)

    if match is None:
        raise OptionIdentityError(
            "Option symbol has an invalid OCC/OSI format."
        )

    root_field = match.group("root")

    if len(root_field) != 6:
        raise OptionIdentityError(
            "Option symbol root field must contain six characters."
        )

    root = root_field.rstrip(" ")

    expiration_text = match.group("expiration")

    try:
        expiration = date(
            2000 + int(expiration_text[0:2]),
            int(expiration_text[2:4]),
            int(expiration_text[4:6]),
        )

    except ValueError as exc:
        raise OptionIdentityError(
            "Option symbol contains an invalid expiration date."
        ) from exc

    option_type: Literal["call", "put"] = (
        "call"
        if match.group("right") == "C"
        else "put"
    )

    strike_millis = int(match.group("strike"))

    if strike_millis <= 0:
        raise OptionIdentityError(
            "Option symbol strike must be positive."
        )

    return OptionIdentity(
        root=root,
        expiration=expiration,
        option_type=option_type,
        strike_millis=strike_millis,
    )
