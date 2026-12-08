"""Provider-independent option contract compatibility metadata."""

from enum import StrEnum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


class ExerciseStyle(StrEnum):
    """Supported option exercise styles."""

    AMERICAN = "american"
    EUROPEAN = "european"


class SettlementType(StrEnum):
    """Supported option settlement mechanisms."""

    PHYSICAL = "physical"
    CASH = "cash"


class DeliverableAssetType(StrEnum):
    """Normalized option deliverable asset categories."""

    EQUITY = "equity"
    CASH = "cash"
    OTHER = "other"


class OptionDeliverable(BaseModel):
    """One component of an option exercise deliverable."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        allow_inf_nan=False,
    )

    symbol: str
    asset_type: DeliverableAssetType

    units: float = Field(gt=0, strict=True)

    currency: str | None = None

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        value = value.strip().upper()

        if not value:
            raise ValueError(
                "Deliverable symbol cannot be empty."
            )

        return value

    @field_validator("currency")
    @classmethod
    def normalize_currency(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        value = value.strip().upper()

        if not value:
            raise ValueError(
                "Currency cannot be empty."
            )

        return value


class OptionContractMetadata(BaseModel):
    """Contract terms relevant to spread compatibility.

    None represents information that has not been
    established by the market-data provider.
    """

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        allow_inf_nan=False,
    )

    non_standard: bool | None = Field(
        default=None,
        strict=True,
    )

    mini: bool | None = Field(
        default=None,
        strict=True,
    )

    exercise_style: ExerciseStyle | None = None

    settlement_type: SettlementType | None = None

    option_root: str | None = None

    deliverables: tuple[OptionDeliverable, ...] | None = None

    @field_validator("option_root")
    @classmethod
    def normalize_option_root(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        value = value.strip().upper()

        if not value:
            raise ValueError(
                "Option root cannot be empty."
            )

        return value
