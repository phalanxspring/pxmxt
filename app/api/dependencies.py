from collections.abc import Generator

from sqlalchemy.orm import Session

from app.database.connection import SessionLocal


def get_db_session() -> Generator[Session, None, None]:
    """Provide one database session per API request."""
    session = SessionLocal()

    try:
        yield session
    finally:
        session.close()
