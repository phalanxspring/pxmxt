"""Timestamped underlying price observations."""

from datetime import datetime, timezone
from enum import StrEnum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


class UnderlyingPriceBasis(StrEnum):
    """Supported underlying price observation methods."""

    BID_ASK_MIDPOINT = "bid_ask_midpoint"

    LAST_TRADE = "last_trade"


class UnderlyingPriceObservation(BaseModel):
    """An explicitly identified underlying price observation.

    The timestamp must describe the price observation,
    not merely the time at which an API response was
    retrieved.

    Unknown delay status remains unknown and must not
    be interpreted as confirmation of real-time data.
    """

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        allow_inf_nan=False,
    )

    symbol: str

    price: float = Field(
        gt=0,
        strict=True,
    )

    observed_at: datetime

    basis: UnderlyingPriceBasis

    source: str

    is_delayed: bool | None = Field(
        default=None,
        strict=True,
    )

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(
        cls,
        value: str,
    ) -> str:
        value = value.strip().upper()

        if not value:
            raise ValueError(
                "Underlying symbol cannot be empty."
            )

        return value

    @field_validator("source")
    @classmethod
    def normalize_source(
        cls,
        value: str,
    ) -> str:
        value = value.strip().lower()

        if not value:
            raise ValueError(
                "Price observation source cannot be empty."
            )

        return value

    @field_validator(
        "observed_at",
        mode="before",
    )
    @classmethod
    def validate_timestamp_input(
        cls,
        value,
    ):
        if not isinstance(
            value,
            (datetime, str),
        ):
            raise ValueError(
                "Observation timestamp must be a "
                "datetime or datetime string."
            )

        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError as exc:
                raise ValueError(
                    "Observation timestamp must be an "
                    "ISO-formatted datetime."
                ) from exc

        return value

    @field_validator("observed_at")
    @classmethod
    def normalize_timestamp(
        cls,
        value: datetime,
    ) -> datetime:
        if (
            value.tzinfo is None
            or value.utcoffset() is None
        ):
            raise ValueError(
                "Observation timestamp must "
                "include a timezone."
            )

        return value.astimezone(timezone.utc)
