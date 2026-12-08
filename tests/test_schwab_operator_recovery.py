"""Tests for controlled Schwab operator credential recovery."""

import os
import stat

import pytest

from app.data.providers.schwab_auth_state import SchwabAuthError
from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
)
from app.data.providers.schwab_token_recovery import (
    SchwabTokenRecovery,
)
from app.data.providers.schwab_operator_recovery import (
    recover_schwab_credentials,
)


CREDENTIALS = b'{"synthetic": "credentials"}'


@pytest.fixture
def token_path(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    return directory / "schwab-token.json"


def create_token(path):
    path.write_bytes(CREDENTIALS)
    path.chmod(0o600)


def test_recovery_archives_existing_credentials(token_path):
    create_token(token_path)

    archived = recover_schwab_credentials(token_path)

    assert archived is not None
    assert archived.is_file()
    assert archived.read_bytes() == CREDENTIALS
    assert not token_path.exists()


def test_recovery_creates_durable_marker(token_path):
    create_token(token_path)

    recover_schwab_credentials(token_path)

    marker = token_path.with_name(
        token_path.name + ".recovery"
    )

    assert marker.is_file()
    assert stat.S_IMODE(marker.stat().st_mode) == 0o600


def test_recovery_preserves_existing_marker(token_path):
    create_token(token_path)

    with SchwabTokenOwnership(token_path) as ownership:
        recovery = SchwabTokenRecovery(ownership)
        recovery.begin()

    recover_schwab_credentials(token_path)

    assert recovery.marker_path.is_file()


def test_recovery_without_token_still_establishes_marker(token_path):
    archived = recover_schwab_credentials(token_path)

    assert archived is None

    marker = token_path.with_name(
        token_path.name + ".recovery"
    )

    assert marker.is_file()


def test_recovery_does_not_overwrite_existing_archives(token_path):
    create_token(token_path)

    first = recover_schwab_credentials(token_path)

    create_token(token_path)

    second = recover_schwab_credentials(token_path)

    assert first != second
    assert first.read_bytes() == CREDENTIALS
    assert second.read_bytes() == CREDENTIALS


def test_recovery_rejects_invalid_marker(token_path):
    create_token(token_path)

    marker = token_path.with_name(
        token_path.name + ".recovery"
    )

    marker.mkdir(mode=0o700)

    with pytest.raises(SchwabAuthError):
        recover_schwab_credentials(token_path)

    assert token_path.read_bytes() == CREDENTIALS


def test_recovery_preserves_credentials_on_archive_failure(
    token_path,
    monkeypatch,
):
    create_token(token_path)

    monkeypatch.setattr(
        "app.data.providers.schwab_credential_archive.os.rename",
        lambda *args: (_ for _ in ()).throw(
            OSError("Synthetic archival failure")
        ),
    )

    with pytest.raises(SchwabAuthError):
        recover_schwab_credentials(token_path)

    assert token_path.read_bytes() == CREDENTIALS

    marker = token_path.with_name(
        token_path.name + ".recovery"
    )

    assert marker.is_file()


def test_recovery_releases_ownership_after_completion(token_path):
    recover_schwab_credentials(token_path)

    with SchwabTokenOwnership(token_path) as ownership:
        ownership.require_owned()


def test_recovery_releases_ownership_after_failure(
    token_path,
    monkeypatch,
):
    create_token(token_path)

    monkeypatch.setattr(
        "app.data.providers.schwab_credential_archive.os.rename",
        lambda *args: (_ for _ in ()).throw(
            OSError("Synthetic archival failure")
        ),
    )

    with pytest.raises(SchwabAuthError):
        recover_schwab_credentials(token_path)

    with SchwabTokenOwnership(token_path) as ownership:
        ownership.require_owned()
