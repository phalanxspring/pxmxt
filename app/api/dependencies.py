
"""Dependency construction for the trading platform API."""

from collections.abc import Callable, Generator

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.data.resource_limits import (
    DEFAULT_MAX_OPTION_CONTRACTS,
)
from app.data.services.market_data import MarketDataService
from app.services.opportunity_discovery import (
    OpportunityDiscoveryService,
)
from app.services.opportunity_limits import (
    DEFAULT_OPPORTUNITY_LIMITS,
)


def get_db_session() -> Generator[Session, None, None]:
    """Provide one database session per API request."""

    session = SessionLocal()

    try:
        yield session
    finally:
        session.close()


def get_market_data_service() -> MarketDataService:
    """Provide a market-data service for existing endpoints."""

    from app.data.services.factory import (
        create_market_data_service,
    )
    from app.data.services.market_data import (
        MarketDataServiceError,
    )

    try:
        return create_market_data_service(
            max_contracts=DEFAULT_MAX_OPTION_CONTRACTS,
        )

    except MarketDataServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail="Market-data service is unavailable.",
        ) from exc


def create_opportunity_discovery_service() -> (
    OpportunityDiscoveryService
):
    """Construct a resource-bounded discovery service."""

    from app.data.services.factory import (
        create_market_data_service,
    )
    from app.data.services.market_data import (
        MarketDataServiceError,
    )

    limits = DEFAULT_OPPORTUNITY_LIMITS

    try:
        market_data = create_market_data_service(
            max_contracts=limits.max_contracts,
        )

    except MarketDataServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail="Market-data service is unavailable.",
        ) from exc

    return OpportunityDiscoveryService(
        market_data,
        limits=limits,
    )


def get_opportunity_discovery_factory() -> Callable[
    [],
    OpportunityDiscoveryService,
]:
    """Return a factory without initializing market data."""

    return create_opportunity_discovery_service
