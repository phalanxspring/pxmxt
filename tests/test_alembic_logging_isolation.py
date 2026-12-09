"""Verify Alembic does not overwrite application logging."""

import logging
import os
import subprocess
import sys

from pathlib import Path

import pytest

from alembic import command
from alembic.config import Config


ROOT = Path(__file__).resolve().parents[1]

PREVIOUS = "bde1e1719d76"
REVISION = "c8f42a91e603"

LOGGER_NAMES = (
    "app.api.routes.opportunities",
    "app.monitoring.engine",
    "app.database.services.monitoring",
)

OPERATIONS = (
    "upgrade",
    "downgrade",
    "check",
    "reupgrade",
)


@pytest.fixture
def migration_config(tmp_path, monkeypatch):
    database = tmp_path / "logging-test.db"

    assert not database.exists()

    monkeypatch.setenv(
        "DATABASE_URL",
        f"sqlite:///{database}",
    )

    config = Config(str(ROOT / "alembic.ini"))

    config.set_main_option(
        "script_location",
        str(ROOT / "migrations"),
    )

    return config


def execute_operation(config, operation):
    if operation == "upgrade":
        command.upgrade(config, REVISION)

    elif operation == "downgrade":
        command.upgrade(config, REVISION)
        command.downgrade(config, PREVIOUS)

    elif operation == "check":
        command.upgrade(config, REVISION)
        command.upgrade(config, "head")
        command.check(config)

    elif operation == "reupgrade":
        command.upgrade(config, REVISION)
        command.downgrade(config, PREVIOUS)
        command.upgrade(config, REVISION)

    else:
        raise AssertionError(operation)


def logger_state(logger):
    return (
        logger.disabled,
        logger.level,
        logger.getEffectiveLevel(),
        logger.propagate,
        tuple(logger.handlers),
        tuple(logger.filters),
    )


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("logger_name", LOGGER_NAMES)
def test_programmatic_migration_preserves_logging(
    migration_config,
    caplog,
    operation,
    explicit,
    logger_name,
):
    config = migration_config

    if explicit:
        config.attributes["configure_logging"] = False

    logger = logging.getLogger(logger_name)
    root = logging.getLogger()

    with caplog.at_level(logging.ERROR, logger=logger_name):
        before_logger = logger_state(logger)
        before_root = logger_state(root)

        execute_operation(config, operation)

        assert logger_state(logger) == before_logger
        assert logger_state(root) == before_root

        assert logger.isEnabledFor(logging.ERROR)

        message = (
            f"logging-isolation-{operation}-{logger_name}"
        )

        logger.error(message)

        assert any(
            record.name == logger_name
            and record.getMessage() == message
            for record in caplog.records
        )


@pytest.mark.parametrize("operation", OPERATIONS)
def test_disabled_logger_remains_disabled(
    migration_config,
    operation,
    monkeypatch,
):
    logger = logging.getLogger(
        "app.tests.disabled_migration_probe"
    )

    monkeypatch.setattr(logger, "disabled", True)

    before = logger_state(logger)

    execute_operation(
        migration_config,
        operation,
    )

    assert logger_state(logger) == before


@pytest.mark.parametrize(
    "value",
    [None, 0, 1, "true", "false", [], {}],
)
def test_invalid_logging_configuration_rejected(
    migration_config,
    value,
):
    migration_config.attributes["configure_logging"] = value

    with pytest.raises(
        TypeError,
        match="configure_logging must be a boolean",
    ):
        command.upgrade(
            migration_config,
            REVISION,
        )


def test_cli_logging_preserved(tmp_path):
    database = tmp_path / "cli-migration.db"

    assert not database.exists()

    environment = os.environ.copy()

    environment["DATABASE_URL"] = (
        f"sqlite:///{database}"
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(ROOT / "alembic.ini"),
            "upgrade",
            REVISION,
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )

    assert database.exists()

    assert "Running upgrade" in result.stderr
    assert REVISION in result.stderr


@pytest.mark.parametrize("enabled", [True, False])
def test_explicit_logging_ownership_in_subprocess(
    tmp_path,
    enabled,
):
    database = tmp_path / "explicit-logging.db"

    assert not database.exists()

    environment = os.environ.copy()

    environment["DATABASE_URL"] = (
        f"sqlite:///{database}"
    )

    script = """
import logging
import sys

from alembic import command
from alembic.config import Config

enabled = sys.argv[1] == "true"

logger = logging.getLogger(
    "app.tests.explicit_logging_probe"
)

root = logging.getLogger()

handler = logging.StreamHandler()

root.addHandler(handler)

assert not logger.disabled
assert handler in root.handlers

config = Config("alembic.ini")

config.attributes["configure_logging"] = enabled

command.upgrade(config, "c8f42a91e603")

if enabled:
    assert logger.disabled
    assert handler not in root.handlers
else:
    assert not logger.disabled
    assert handler in root.handlers

print("Explicit logging ownership: PASS")
"""

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            str(enabled).lower(),
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )

    assert database.exists()

    assert (
        "Explicit logging ownership: PASS"
        in result.stdout
    )
