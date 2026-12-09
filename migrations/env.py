
from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import engine_from_config, pool

from app.database.base import Base
from app.database import models  # noqa: F401


# Load application environment variables.
load_dotenv()

# Alembic Config object.
config = context.config

# Configure logging for CLI execution by default.
# Programmatic callers retain ownership of process-wide logging.
configure_logging = config.attributes.get(
    "configure_logging",
    config.cmd_opts is not None,
)

if not isinstance(configure_logging, bool):
    raise TypeError("configure_logging must be a boolean.")

if configure_logging and config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Register application database models.
target_metadata = Base.metadata

# Read the database URL from the application environment.
database_url = os.getenv(
    "DATABASE_URL",
    "sqlite:///./trading_platform.db",
)

# Override the placeholder URL in alembic.ini.
# Escape percent signs for ConfigParser interpolation.
config.set_main_option(
    "sqlalchemy.url",
    database_url.replace("%", "%%"),
)


def run_migrations_offline() -> None:
    """Run migrations without creating an Engine."""

    url = config.get_main_option("sqlalchemy.url")

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations using a live database connection."""

    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        pool_pre_ping=True,
    )

    try:
        # Explicitly manage the database transaction.
        with connectable.begin() as connection:

            # Enforce foreign-key constraints on SQLite.
            if connection.dialect.name == "sqlite":
                connection.exec_driver_sql(
                    "PRAGMA foreign_keys=ON"
                )

            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )

            with context.begin_transaction():
                context.run_migrations()

    finally:
        connectable.dispose()


# Select the appropriate migration execution mode.
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
