
from __future__ import annotations

import os
from collections.abc import Generator

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.database.base import Base

load_dotenv()


def create_database_engine(
    database_url: str | None = None,
    *,
    echo: bool | None = None,
) -> Engine:
    """
    Create a SQLAlchemy engine.

    Defaults to a local SQLite database for development.
    PostgreSQL can be selected through DATABASE_URL.
    """
    url = database_url or os.getenv(
        "DATABASE_URL",
        "sqlite:///./trading_platform.db",
    )

    if not url.strip():
        raise ValueError("DATABASE_URL must not be empty")

    if echo is None:
        echo = os.getenv("DATABASE_ECHO", "false").lower() in {
            "1",
            "true",
            "yes",
        }

    connect_args = {}

    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    database_engine = create_engine(
        url,
        echo=echo,
        pool_pre_ping=True,
        connect_args=connect_args,
    )

    if database_engine.dialect.name == "sqlite":

        @event.listens_for(database_engine, "connect")
        def enable_sqlite_foreign_keys(
            dbapi_connection,
            connection_record,
        ):
            """Enable SQLite foreign-key enforcement per connection."""
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
            finally:
                cursor.close()

    return database_engine


def create_session_factory(
    engine: Engine,
) -> sessionmaker[Session]:
    """Create a session factory bound to a database engine."""
    return sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )


def initialize_database(target_engine: Engine | None = None) -> None:
    """
    Create all registered database tables.

    Intended for initial development and isolated tests.
    Production schema changes will use Alembic migrations.
    """
    if target_engine is None:
        target_engine = engine

    # Import models so their tables are registered with Base.metadata.
    from app.database import models  # noqa: F401

    Base.metadata.create_all(bind=target_engine)


engine = create_database_engine()
SessionLocal = create_session_factory(engine)


def get_db_session() -> Generator[Session, None, None]:
    """
    Yield a database session and always close it afterward.

    Transaction commits and rollbacks are managed by the caller.
    """
    session = SessionLocal()

    try:
        yield session
    finally:
        session.close()
