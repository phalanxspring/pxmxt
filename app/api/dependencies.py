from collections.abc import Generator

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal


def get_db_session() -> Generator[Session, None, None]:
    """Provide one database session per API request."""
    session = SessionLocal()

    try:
        yield session
    finally:
        session.close()


def get_market_data_service():
    """Provide a market-data service when an endpoint requests one."""
    from app.data.services.factory import create_market_data_service
    from app.data.services.market_data import MarketDataServiceError

    try:
        return create_market_data_service()
    except MarketDataServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail="Market-data service is unavailable.",
        ) from exc
