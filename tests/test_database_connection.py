
from __future__ import annotations

import pytest
from sqlalchemy import text

from app.database.connection import (
    create_database_engine,
    create_session_factory,
)


def test_create_database_engine_uses_sqlite_foreign_keys():
    engine = create_database_engine("sqlite://")

    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("PRAGMA foreign_keys")
            ).scalar_one()

        assert result == 1
    finally:
        engine.dispose()


def test_sqlite_foreign_keys_enabled_on_each_connection():
    engine = create_database_engine("sqlite://")

    try:
        with engine.connect() as first_connection:
            first_result = first_connection.execute(
                text("PRAGMA foreign_keys")
            ).scalar_one()

        with engine.connect() as second_connection:
            second_result = second_connection.execute(
                text("PRAGMA foreign_keys")
            ).scalar_one()

        assert first_result == 1
        assert second_result == 1
    finally:
        engine.dispose()


def test_create_session_factory_binds_engine():
    engine = create_database_engine("sqlite://")

    try:
        session_factory = create_session_factory(engine)

        with session_factory() as session:
            result = session.execute(
                text("SELECT 1")
            ).scalar_one()

        assert result == 1
    finally:
        engine.dispose()


def test_create_database_engine_rejects_empty_url():
    with pytest.raises(ValueError, match="must not be empty"):
        create_database_engine("   ")


def test_create_database_engine_disables_echo_by_default(monkeypatch):
    monkeypatch.delenv("DATABASE_ECHO", raising=False)

    engine = create_database_engine("sqlite://")

    try:
        assert engine.echo is False
    finally:
        engine.dispose()


def test_create_database_engine_can_enable_echo(monkeypatch):
    monkeypatch.setenv("DATABASE_ECHO", "true")

    engine = create_database_engine("sqlite://")

    try:
        assert engine.echo is True
    finally:
        engine.dispose()
