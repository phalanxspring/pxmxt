
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.data.chain_metadata import (
    OptionChainMetadata,
)

from app.data.contract_metadata import (
    OptionContractMetadata,
)

from app.data.option_ingestion import (
    OptionChainIngestionReport,
)

from app.data.underlying_price import (
    UnderlyingPriceObservation,
)


class OptionContract(BaseModel):
    """Standardized identity and terms of an option contract."""

    model_config = ConfigDict(frozen=True)

    underlying_symbol: str
    contract_symbol: str
    option_type: Literal["call", "put"]
    strike: float = Field(gt=0)
    expiration: date
    multiplier: int = Field(default=100, gt=0)

    metadata: OptionContractMetadata = Field(
        default_factory=OptionContractMetadata,
    )

    @field_validator("underlying_symbol", "contract_symbol")
    @classmethod
    def normalize_symbols(cls, value: str) -> str:
        value = value.strip().upper()
        if not value:
            raise ValueError("Symbol cannot be empty.")
        return value


class OptionQuote(BaseModel):
    """Market quote and liquidity information for one option contract."""

    model_config = ConfigDict(frozen=True)

    contract: OptionContract

    bid: float = Field(ge=0)
    ask: float = Field(ge=0)
    last: float | None = Field(default=None, ge=0)

    bid_size: int = Field(default=0, ge=0)
    ask_size: int = Field(default=0, ge=0)

    volume: int | None = Field(default=None, ge=0)
    open_interest: int | None = Field(default=None, ge=0)

    implied_volatility: float | None = Field(default=None, gt=0)
    underlying_price: float | None = Field(default=None, gt=0)

    quote_timestamp: datetime
    source: str | None = None

    @model_validator(mode="after")
    def validate_market(self):
        if self.ask < self.bid:
            raise ValueError("Ask cannot be lower than bid.")

        if self.quote_timestamp.tzinfo is None:
            raise ValueError("Quote timestamp must include a timezone.")

        if self.quote_timestamp.utcoffset() is None:
            raise ValueError("Quote timestamp must include a valid UTC offset.")

        return self


class OptionChain(BaseModel):
    """A snapshot of option quotes for one underlying symbol."""

    model_config = ConfigDict(frozen=True)

    underlying_symbol: str
    underlying_price: float = Field(gt=0)
    as_of: datetime
    contracts: list[OptionQuote]

    metadata: OptionChainMetadata = Field(
        default_factory=OptionChainMetadata,
    )

    underlying_observations: tuple[
        UnderlyingPriceObservation, ...
    ] = ()

    ingestion_report: OptionChainIngestionReport | None = None

    @field_validator("underlying_symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        value = value.strip().upper()
        if not value:
            raise ValueError("Underlying symbol cannot be empty.")
        return value

    @model_validator(mode="after")
    def validate_chain(self):
        if self.as_of.tzinfo is None or self.as_of.utcoffset() is None:
            raise ValueError("Chain timestamp must include a timezone.")

        for observation in self.underlying_observations:
            if (
                observation.symbol
                != self.underlying_symbol
            ):
                raise ValueError(
                    "Every underlying price observation "
                    "must belong to the chain underlying."
                )

        seen = set()

        for quote in self.contracts:
            if quote.contract.underlying_symbol != self.underlying_symbol:
                raise ValueError(
                    "Every contract must belong to the chain underlying."
                )

            symbol = quote.contract.contract_symbol

            if symbol in seen:
                raise ValueError(f"Duplicate contract: {symbol}")

            seen.add(symbol)

        if self.ingestion_report is not None:
            report = self.ingestion_report

            if report.normalized_contract_count != len(self.contracts):
                raise ValueError(
                    "Ingestion normalized contract count "
                    "does not match the option chain."
                )

            rejected_symbols = {
                quote.contract_symbol
                for quote in report.rejected_quotes
            }

            if seen.intersection(rejected_symbols):
                raise ValueError(
                    "A contract cannot be both normalized "
                    "and quarantined."
                )

        return self
