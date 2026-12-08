from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.data.underlying_price import (
    UnderlyingPriceObservation,
)

from app.data.chain_metadata import (
    OptionChainMetadata,
)

from app.data.contract_metadata import (
    OptionContractMetadata,
)
from app.data.option_ingestion import (
    OptionChainIngestionReport,
)


class UnderlyingQuoteResponse(BaseModel):
    """API representation of an underlying equity or ETF quote."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    bid: float
    ask: float
    last: float | None
    quote_timestamp: datetime
    source: str | None


class OptionContractResponse(BaseModel):
    """API representation of an option contract."""

    model_config = ConfigDict(frozen=True, from_attributes=True)

    underlying_symbol: str
    contract_symbol: str
    option_type: Literal["call", "put"]
    strike: float
    expiration: date
    multiplier: int

    metadata: OptionContractMetadata = Field(
        default_factory=OptionContractMetadata,
    )


class OptionQuoteResponse(BaseModel):
    """API representation of an option contract quote."""

    model_config = ConfigDict(frozen=True, from_attributes=True)

    contract: OptionContractResponse
    bid: float
    ask: float
    last: float | None
    bid_size: int
    ask_size: int
    volume: int | None
    open_interest: int | None
    implied_volatility: float | None
    underlying_price: float | None
    quote_timestamp: datetime
    source: str | None


class OptionChainResponse(BaseModel):
    """API representation of an option-chain snapshot."""

    model_config = ConfigDict(frozen=True)

    underlying_symbol: str
    underlying_price: float
    as_of: datetime
    contracts: list[OptionQuoteResponse]

    metadata: OptionChainMetadata = Field(
        default_factory=OptionChainMetadata,
    )

    underlying_observations: tuple[
        UnderlyingPriceObservation, ...
    ] = ()

    ingestion_report: OptionChainIngestionReport | None = None


class HistoricalPriceBarResponse(BaseModel):
    """API representation of a normalized historical OHLCV bar."""

    model_config = ConfigDict(frozen=True)

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int
