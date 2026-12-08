"""Provider-independent option-chain quality metadata."""

from datetime import datetime, timezone

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


class OptionChainMetadata(BaseModel):
    """Market-data quality and completeness information.

    None represents information that has not been
    established by the market-data provider.

    The underlying quote timestamp is independent of
    the option-chain retrieval timestamp and individual
    option quote timestamps.
    """

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        allow_inf_nan=False,
    )

    is_delayed: bool | None = Field(
        default=None,
        strict=True,
    )

    is_truncated: bool | None = Field(
        default=None,
        strict=True,
    )

    underlying_is_delayed: bool | None = Field(
        default=None,
        strict=True,
    )

    underlying_quote_timestamp: datetime | None = None

    @field_validator("underlying_quote_timestamp")
    @classmethod
    def normalize_underlying_timestamp(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None

        if (
            value.tzinfo is None
            or value.utcoffset() is None
        ):
            raise ValueError(
                "Underlying quote timestamp must "
                "include a timezone."
            )

        return value.astimezone(timezone.utc)
