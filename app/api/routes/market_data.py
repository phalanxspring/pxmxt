from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.auth import get_current_user
from app.api.dependencies import get_market_data_service
from app.data.resource_limits import (
    DEFAULT_MAX_OPTION_STRIKES,
    MarketDataResourceLimitError,
)
from app.data.services.market_data import (
    MarketDataService,
    MarketDataServiceError,
)
from app.schemas.market_data import (
    HistoricalPriceBarResponse,
    OptionChainResponse,
    UnderlyingQuoteResponse,
)


router = APIRouter(
    prefix="/api/v1/market-data",
    tags=["market-data"],
    dependencies=[Depends(get_current_user)],
)


@router.get(
    "/quotes/{symbol}",
    response_model=UnderlyingQuoteResponse,
)
def get_underlying_quote(
    symbol: str,
    service: MarketDataService = Depends(get_market_data_service),
) -> UnderlyingQuoteResponse:
    """Retrieve the latest quote for an underlying symbol."""
    try:
        quote = service.get_underlying_quote(symbol)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
    except MarketDataServiceError as exc:
        raise HTTPException(
            status_code=502,
            detail="Unable to retrieve market data.",
        ) from exc

    return UnderlyingQuoteResponse.model_validate(quote.model_dump())


@router.get(
    "/option-chains/{symbol}",
    response_model=OptionChainResponse,
)
def get_option_chain(
    symbol: str,
    from_date: date | None = None,
    to_date: date | None = None,
    option_type: Literal["call", "put"] | None = None,
    strike_count: int | None = Query(
        default=None,
        gt=0,
        le=DEFAULT_MAX_OPTION_STRIKES,
    ),
    service: MarketDataService = Depends(get_market_data_service),
) -> OptionChainResponse:
    """Retrieve an option chain for an underlying symbol."""
    try:
        chain = service.get_option_chain(
            symbol,
            from_date=from_date,
            to_date=to_date,
            option_type=option_type,
            strike_count=strike_count,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
    except MarketDataResourceLimitError as exc:
        raise HTTPException(
            status_code=422,
            detail=(
                "Option-chain request exceeds the resource "
                "budget. Narrow the expiration range "
                "or strike count."
            ),
        ) from exc
    except MarketDataServiceError as exc:
        raise HTTPException(
            status_code=502,
            detail="Unable to retrieve option-chain data.",
        ) from exc

    return OptionChainResponse.model_validate(chain.model_dump())


@router.get(
    "/history/{symbol}",
    response_model=list[HistoricalPriceBarResponse],
)
def get_historical_prices(
    symbol: str,
    start_date: date,
    end_date: date,
    service: MarketDataService = Depends(get_market_data_service),
) -> list[HistoricalPriceBarResponse]:
    """Retrieve historical daily OHLCV bars for an underlying symbol."""
    try:
        bars = service.get_historical_prices(
            symbol,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
    except MarketDataServiceError as exc:
        raise HTTPException(
            status_code=502,
            detail="Unable to retrieve historical market data.",
        ) from exc

    return [
        HistoricalPriceBarResponse.model_validate(bar.model_dump())
        for bar in bars
    ]
