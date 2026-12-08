"""Verify OAuth recovery across abrupt process termination."""

import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from time import time

import pytest

from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
)
from app.data.providers.schwab_token_recovery import (
    SchwabTokenRecovery,
    SchwabTokenRecoveryError,
)


WORKER = r"""
import sys
from pathlib import Path

import httpx2

from schwab import auth

from app.data.providers import schwab_auth
from app.data.providers.schwab import SchwabMarketDataProvider
from app.data.providers.schwab_auth import get_schwab_client

from tests.test_schwab_oauth_concurrency import (
    SimulatedOAuthServer,
)

mode = sys.argv[1]

server = SimulatedOAuthServer()

settings = schwab_auth.SchwabOAuthSettings.from_environment()

marker = settings.token_path.with_name(
    settings.token_path.name + ".recovery"
)

original_factory = auth.OAuth2Client
original_writer = schwab_auth._write_token


def pause_for_termination():
    print("READY_FOR_TERMINATION", flush=True)

    # The parent deliberately terminates this process.
    import threading
    threading.Event().wait()


def transport_handler(request):
    if request.method == "POST":
        assert marker.is_file()

        if mode == "during_refresh":
            pause_for_termination()

    return server.handle_request(request)


def offline_factory(*args, **kwargs):
    kwargs["transport"] = httpx2.MockTransport(
        transport_handler
    )
    kwargs["trust_env"] = False

    return original_factory(*args, **kwargs)


def observed_writer(settings, token):
    assert marker.is_file()

    if mode == "before_persistence":
        pause_for_termination()

    original_writer(settings, token)

    if mode == "after_persistence":
        pause_for_termination()


auth.OAuth2Client = offline_factory
schwab_auth._write_token = observed_writer

if mode == "restart":
    def forbidden_factory(*args, **kwargs):
        print("UNEXPECTED_SDK_INITIALIZATION", flush=True)
        raise AssertionError(
            "Recovery must block SDK initialization."
        )

    auth.client_from_access_functions = forbidden_factory

    from app.data.providers.schwab_token_recovery import (
        SchwabTokenRecoveryError,
    )

    try:
        get_schwab_client()
    except SchwabTokenRecoveryError:
        print("RECOVERY_BLOCKED", flush=True)
        sys.exit(0)

    raise AssertionError(
        "Unfinished recovery transaction was accepted."
    )

client = get_schwab_client()

provider = SchwabMarketDataProvider(client)

quote = provider.get_underlying_quote("SPY")

assert quote.symbol == "SPY"

assert not marker.exists()

print("REQUEST_COMPLETED", flush=True)
"""


@pytest.fixture
def process_environment(tmp_path):
    directory = tmp_path / "private"

    directory.mkdir(mode=0o700)

    token_path = directory / "schwab-token.json"

    original_token = {
        "creation_timestamp": int(time()) - 7200,
        "token": {
            "access_token": "synthetic-old-access-token",
            "refresh_token": "synthetic-refresh-token",
            "token_type": "Bearer",
            "expires_at": int(time()) - 3600,
        },
    }

    token_path.write_text(
        json.dumps(original_token),
        encoding="utf-8",
    )

    token_path.chmod(0o600)

    environment = os.environ.copy()

    environment.update(
        {
            "SCHWAB_API_KEY": "synthetic-client-id",
            "SCHWAB_APP_SECRET": "synthetic-client-secret",
            "SCHWAB_CALLBACK_URL": (
                "https://127.0.0.1:8182"
            ),
            "SCHWAB_TOKEN_PATH": str(token_path),
            "PYTHONUNBUFFERED": "1",
        }
    )

    return environment, token_path, original_token


def start_worker(environment, mode):
    return subprocess.Popen(
        [
            sys.executable,
            "-c",
            WORKER,
            mode,
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def terminate_at_checkpoint(environment, mode):
    import selectors

    process = start_worker(environment, mode)

    try:
        with selectors.DefaultSelector() as selector:
            selector.register(
                process.stdout,
                selectors.EVENT_READ,
            )

            events = selector.select(timeout=10)

            assert events, (
                "Worker did not reach termination checkpoint."
            )

            line = process.stdout.readline().strip()

            assert line == "READY_FOR_TERMINATION", line

        process.kill()

        stdout, stderr = process.communicate(timeout=5)

        assert process.returncode == -signal.SIGKILL

    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)


def assert_restart_blocked(environment):
    process = start_worker(environment, "restart")

    try:
        stdout, stderr = process.communicate(timeout=10)

        assert process.returncode == 0, stderr
        assert "RECOVERY_BLOCKED" in stdout

        assert (
            "UNEXPECTED_SDK_INITIALIZATION"
            not in stdout
        )

    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)


@pytest.mark.parametrize(
    "mode",
    [
        "during_refresh",
        "before_persistence",
        "after_persistence",
    ],
)
def test_process_termination_preserves_recovery(
    process_environment,
    mode,
):
    environment, token_path, original_token = (
        process_environment
    )

    marker = token_path.with_name(
        token_path.name + ".recovery"
    )

    assert not marker.exists()

    terminate_at_checkpoint(environment, mode)

    assert marker.is_file()

    assert marker.stat().st_mode & 0o777 == 0o600

    persisted = json.loads(
        token_path.read_text(encoding="utf-8")
    )

    if mode == "after_persistence":
        assert persisted != original_token
    else:
        assert persisted == original_token

    # The operating system must release the dead
    # process's advisory ownership lock.
    with SchwabTokenOwnership(token_path) as ownership:
        recovery = SchwabTokenRecovery(ownership)

        with pytest.raises(SchwabTokenRecoveryError):
            recovery.require_clean()

    # A completely new interpreter must refuse
    # authentication before constructing an SDK client.
    assert_restart_blocked(environment)

    assert marker.is_file()


def test_successful_process_exit_allows_reuse(
    process_environment,
):
    environment, token_path, _ = process_environment

    marker = token_path.with_name(
        token_path.name + ".recovery"
    )

    for _ in range(2):
        process = start_worker(
            environment,
            "normal",
        )

        try:
            stdout, stderr = process.communicate(
                timeout=10
            )

            assert process.returncode == 0, stderr

            assert "REQUEST_COMPLETED" in stdout

            assert not marker.exists()

        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=5)

    with SchwabTokenOwnership(token_path) as ownership:
        recovery = SchwabTokenRecovery(ownership)

        recovery.require_clean()
