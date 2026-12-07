from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class UnderlyingQuote(BaseModel):
    """Normalized quote for an underlying equity or ETF."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    bid: float = Field(ge=0)
    ask: float = Field(ge=0)
    last: float | None = Field(default=None, ge=0)
    quote_timestamp: datetime
    source: str | None = None

    @model_validator(mode="after")
    def validate_quote(self):
        if self.ask < self.bid:
            raise ValueError("Ask cannot be lower than bid.")

        if (
            self.quote_timestamp.tzinfo is None
            or self.quote_timestamp.utcoffset() is None
        ):
            raise ValueError("Quote timestamp must include a timezone.")

        if not self.symbol.strip():
            raise ValueError("Symbol cannot be empty.")

        object.__setattr__(self, "symbol", self.symbol.strip().upper())
        return self


class HistoricalPriceBar(BaseModel):
    """Normalized OHLCV historical price bar."""

    model_config = ConfigDict(frozen=True)

    timestamp: datetime
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_bar(self):
        if self.timestamp.tzinfo is None or self.timestamp.utcoffset() is None:
            raise ValueError("Bar timestamp must include a timezone.")

        if self.high < max(self.open, self.close, self.low):
            raise ValueError("High must be at least as large as all other prices.")

        if self.low > min(self.open, self.close, self.high):
            raise ValueError("Low must be no greater than all other prices.")

        return self
