"""Regression tests for controlled Schwab credential archival."""

import os
import stat
from unittest.mock import Mock

import pytest

from app.data.providers.schwab_auth_state import (
    SchwabAuthError,
)
from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
)
from app.data.providers.schwab_token_recovery import (
    SchwabTokenRecovery,
)
from app.data.providers.schwab_credential_archive import (
    archive_schwab_credentials,
)


SYNTHETIC_CREDENTIALS = b'{"synthetic": "credentials"}'


@pytest.fixture
def token_path(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)

    return directory / "schwab-token.json"


@pytest.fixture
def recovery_context(token_path):
    with SchwabTokenOwnership(token_path) as ownership:
        recovery = SchwabTokenRecovery(ownership)
        recovery.begin()

        yield ownership, recovery


def create_token(token_path):
    token_path.write_bytes(SYNTHETIC_CREDENTIALS)
    token_path.chmod(0o600)


def archive(token_path, recovery_context):
    ownership, recovery = recovery_context

    return archive_schwab_credentials(
        token_path,
        ownership=ownership,
        recovery=recovery,
    )


def test_archive_preserves_original_credentials(
    token_path,
    recovery_context,
):
    create_token(token_path)

    archived = archive(token_path, recovery_context)

    assert archived is not None
    assert archived.is_file()
    assert archived.read_bytes() == SYNTHETIC_CREDENTIALS
    assert not token_path.exists()


def test_archive_uses_private_permissions(
    token_path,
    recovery_context,
):
    create_token(token_path)

    archived = archive(token_path, recovery_context)

    assert stat.S_IMODE(
        archived.stat().st_mode
    ) == 0o600

    assert stat.S_IMODE(
        archived.parent.stat().st_mode
    ) == 0o700

    assert archived.stat().st_uid == os.geteuid()


def test_archive_preserves_recovery_marker(
    token_path,
    recovery_context,
):
    create_token(token_path)

    ownership, recovery = recovery_context

    archive(token_path, recovery_context)

    assert recovery.marker_path.is_file()
    assert recovery.marker_path.read_bytes() == b""

    with pytest.raises(SchwabAuthError):
        recovery.require_clean()


def test_archive_preserves_exclusive_ownership(
    token_path,
    recovery_context,
):
    create_token(token_path)

    ownership, _ = recovery_context

    archive(token_path, recovery_context)

    assert ownership.acquired
    ownership.require_owned()

    competing = SchwabTokenOwnership(token_path)

    with pytest.raises(SchwabAuthError):
        competing.acquire()


def test_missing_token_allows_recovery(
    token_path,
    recovery_context,
):
    ownership, recovery = recovery_context

    assert archive(
        token_path,
        recovery_context,
    ) is None

    assert recovery.marker_path.exists()
    assert ownership.acquired


def test_archive_requires_ownership(token_path):
    create_token(token_path)

    ownership = SchwabTokenOwnership(token_path)
    recovery = SchwabTokenRecovery(ownership)

    with pytest.raises(SchwabAuthError):
        archive_schwab_credentials(
            token_path,
            ownership=ownership,
            recovery=recovery,
        )

    assert token_path.read_bytes() == SYNTHETIC_CREDENTIALS


def test_archive_requires_recovery_marker(token_path):
    create_token(token_path)

    with SchwabTokenOwnership(token_path) as ownership:
        recovery = SchwabTokenRecovery(ownership)

        with pytest.raises(SchwabAuthError):
            archive_schwab_credentials(
                token_path,
                ownership=ownership,
                recovery=recovery,
            )

    assert token_path.read_bytes() == SYNTHETIC_CREDENTIALS


def test_archive_rejects_mismatched_token_path(
    token_path,
    recovery_context,
):
    other = token_path.with_name("other-token.json")
    create_token(other)

    with pytest.raises(SchwabAuthError):
        archive(other, recovery_context)

    assert other.read_bytes() == SYNTHETIC_CREDENTIALS


def test_archive_rejects_symbolic_link(
    token_path,
    recovery_context,
    tmp_path,
):
    target = tmp_path / "target.json"
    create_token(target)

    token_path.symlink_to(target)

    with pytest.raises(SchwabAuthError):
        archive(token_path, recovery_context)

    assert token_path.is_symlink()
    assert target.read_bytes() == SYNTHETIC_CREDENTIALS


def test_archive_rejects_dangling_symbolic_link(
    token_path,
    recovery_context,
    tmp_path,
):
    token_path.symlink_to(tmp_path / "missing")

    with pytest.raises(SchwabAuthError):
        archive(token_path, recovery_context)

    assert token_path.is_symlink()


def test_archive_rejects_hard_link(
    token_path,
    recovery_context,
):
    create_token(token_path)

    alias = token_path.with_name("token-alias.json")
    alias.hardlink_to(token_path)

    with pytest.raises(SchwabAuthError):
        archive(token_path, recovery_context)

    assert token_path.exists()
    assert alias.read_bytes() == SYNTHETIC_CREDENTIALS


def test_archive_rejects_directory(
    token_path,
    recovery_context,
):
    token_path.mkdir(mode=0o700)

    with pytest.raises(SchwabAuthError):
        archive(token_path, recovery_context)

    assert token_path.is_dir()


def test_archive_rejects_fifo(
    token_path,
    recovery_context,
):
    os.mkfifo(token_path, 0o600)

    with pytest.raises(SchwabAuthError):
        archive(token_path, recovery_context)

    assert stat.S_ISFIFO(token_path.lstat().st_mode)


@pytest.mark.parametrize(
    "mode",
    [0o644, 0o640, 0o666, 0o400, 0o777],
)
def test_archive_rejects_invalid_permissions(
    token_path,
    recovery_context,
    mode,
):
    create_token(token_path)
    token_path.chmod(mode)

    with pytest.raises(SchwabAuthError):
        archive(token_path, recovery_context)

    assert token_path.exists()
    assert stat.S_IMODE(
        token_path.stat().st_mode
    ) == mode


@pytest.mark.parametrize(
    "marker_type",
    ["directory", "symlink", "insecure", "hardlink"],
)
def test_archive_rejects_invalid_recovery_marker(
    token_path,
    recovery_context,
    marker_type,
):
    create_token(token_path)

    _, recovery = recovery_context
    marker = recovery.marker_path

    if marker_type == "directory":
        marker.unlink()
        marker.mkdir(mode=0o700)

    elif marker_type == "symlink":
        marker.unlink()
        marker.symlink_to(token_path)

    elif marker_type == "insecure":
        marker.chmod(0o644)

    elif marker_type == "hardlink":
        alias = marker.with_name("marker-alias")
        alias.hardlink_to(marker)

    with pytest.raises(SchwabAuthError):
        archive(token_path, recovery_context)

    assert token_path.read_bytes() == SYNTHETIC_CREDENTIALS


def test_repeated_archives_never_overwrite(
    token_path,
    recovery_context,
):
    create_token(token_path)

    first = archive(token_path, recovery_context)

    replacement = b'{"synthetic": "replacement"}'

    token_path.write_bytes(replacement)
    token_path.chmod(0o600)

    second = archive(token_path, recovery_context)

    assert first != second
    assert first.read_bytes() == SYNTHETIC_CREDENTIALS
    assert second.read_bytes() == replacement


def test_archive_failure_preserves_active_token(
    token_path,
    recovery_context,
    monkeypatch,
):
    create_token(token_path)

    _, recovery = recovery_context

    monkeypatch.setattr(
        "app.data.providers.schwab_credential_archive.os.rename",
        Mock(side_effect=OSError("Synthetic archival failure")),
    )

    with pytest.raises(SchwabAuthError):
        archive(token_path, recovery_context)

    assert token_path.read_bytes() == SYNTHETIC_CREDENTIALS
    assert recovery.marker_path.exists()
