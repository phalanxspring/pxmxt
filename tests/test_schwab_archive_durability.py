"""Durability and failure-injection tests for credential archival."""

import os
import stat
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.data.providers import schwab_credential_archive as archive_module

from app.data.providers.schwab_auth_state import (
    SchwabAuthError,
)
from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
)
from app.data.providers.schwab_token_recovery import (
    SchwabTokenRecovery,
)


CREDENTIALS = b'{"synthetic": "archival-durability-test"}'


@pytest.fixture
def archive_context(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)

    token_path = directory / "schwab-token.json"

    token_path.write_bytes(CREDENTIALS)
    token_path.chmod(0o600)

    with SchwabTokenOwnership(token_path) as ownership:
        recovery = SchwabTokenRecovery(ownership)
        recovery.begin()

        yield token_path, ownership, recovery


def perform_archive(context):
    token_path, ownership, recovery = context

    return archive_module.archive_schwab_credentials(
        token_path,
        ownership=ownership,
        recovery=recovery,
    )


def find_archived_credentials(token_path):
    return list(
        token_path.parent.glob(
            ".schwab-credential-archive-*/"
            + token_path.name
        )
    )


def assert_recovery_protected(context):
    _, ownership, recovery = context

    assert ownership.acquired
    assert recovery.marker_path.is_file()
    assert recovery.marker_path.read_bytes() == b""

    with pytest.raises(SchwabAuthError):
        recovery.require_clean()


@pytest.mark.parametrize("failure_call", [1, 2])
def test_pre_relocation_sync_failure_preserves_token(
    archive_context,
    monkeypatch,
    failure_call,
):
    token_path, _, _ = archive_context

    original_sync = archive_module._sync_directory
    calls = []

    def failing_sync(path):
        calls.append(path)

        if len(calls) == failure_call:
            raise OSError("Synthetic directory sync failure")

        original_sync(path)

    monkeypatch.setattr(
        archive_module,
        "_sync_directory",
        failing_sync,
    )

    with pytest.raises(SchwabAuthError):
        perform_archive(archive_context)

    assert token_path.read_bytes() == CREDENTIALS
    assert find_archived_credentials(token_path) == []

    assert_recovery_protected(archive_context)


@pytest.mark.parametrize("failure_call", [3, 4])
def test_post_relocation_sync_failure_preserves_archive(
    archive_context,
    monkeypatch,
    failure_call,
):
    token_path, _, _ = archive_context

    original_sync = archive_module._sync_directory
    calls = []

    def failing_sync(path):
        calls.append(path)

        if len(calls) == failure_call:
            raise OSError("Synthetic directory sync failure")

        original_sync(path)

    monkeypatch.setattr(
        archive_module,
        "_sync_directory",
        failing_sync,
    )

    with pytest.raises(SchwabAuthError):
        perform_archive(archive_context)

    assert not token_path.exists()

    archives = find_archived_credentials(token_path)

    assert len(archives) == 1
    assert archives[0].read_bytes() == CREDENTIALS

    assert_recovery_protected(archive_context)


def test_archive_directory_creation_failure(
    archive_context,
    monkeypatch,
):
    token_path, _, _ = archive_context

    monkeypatch.setattr(
        archive_module.tempfile,
        "mkdtemp",
        Mock(
            side_effect=OSError(
                "Synthetic archive creation failure"
            )
        ),
    )

    with pytest.raises(SchwabAuthError):
        perform_archive(archive_context)

    assert token_path.read_bytes() == CREDENTIALS

    assert_recovery_protected(archive_context)


def test_credential_file_is_synced_before_relocation(
    archive_context,
    monkeypatch,
):
    token_path, _, _ = archive_context

    original_fsync = os.fsync
    original_rename = os.rename

    token_inode = token_path.stat().st_ino
    token_device = token_path.stat().st_dev

    events = []

    def tracked_fsync(fd):
        file_stat = os.fstat(fd)

        if (
            stat.S_ISREG(file_stat.st_mode)
            and file_stat.st_ino == token_inode
            and file_stat.st_dev == token_device
        ):
            events.append("credential_synced")

        return original_fsync(fd)

    def tracked_rename(source, destination):
        events.append("credential_relocated")

        return original_rename(source, destination)

    monkeypatch.setattr(
        archive_module.os,
        "fsync",
        tracked_fsync,
    )

    monkeypatch.setattr(
        archive_module.os,
        "rename",
        tracked_rename,
    )

    archived = perform_archive(archive_context)

    assert archived.read_bytes() == CREDENTIALS

    assert "credential_synced" in events
    assert "credential_relocated" in events

    assert (
        events.index("credential_synced")
        < events.index("credential_relocated")
    )


def test_credential_sync_failure_blocks_relocation(
    archive_context,
    monkeypatch,
):
    token_path, _, _ = archive_context

    original_fsync = os.fsync

    token_inode = token_path.stat().st_ino
    token_device = token_path.stat().st_dev

    def failing_fsync(fd):
        file_stat = os.fstat(fd)

        if (
            stat.S_ISREG(file_stat.st_mode)
            and file_stat.st_ino == token_inode
            and file_stat.st_dev == token_device
        ):
            raise OSError("Synthetic credential sync failure")

        return original_fsync(fd)

    monkeypatch.setattr(
        archive_module.os,
        "fsync",
        failing_fsync,
    )

    with pytest.raises(SchwabAuthError):
        perform_archive(archive_context)

    assert token_path.read_bytes() == CREDENTIALS
    assert find_archived_credentials(token_path) == []

    assert_recovery_protected(archive_context)


@pytest.mark.parametrize(
    "target",
    ["credential", "marker"],
)
def test_unexpected_file_owner_blocks_archival(
    archive_context,
    monkeypatch,
    target,
):
    token_path, _, recovery = archive_context

    selected_path = (
        token_path
        if target == "credential"
        else recovery.marker_path
    )

    original_lstat = type(token_path).lstat

    def simulated_lstat(path, *args, **kwargs):
        result = original_lstat(path, *args, **kwargs)

        if path != selected_path:
            return result

        return SimpleNamespace(
            st_mode=result.st_mode,
            st_uid=os.geteuid() + 1,
            st_nlink=result.st_nlink,
        )

    with monkeypatch.context() as patch:
        patch.setattr(
            type(token_path),
            "lstat",
            simulated_lstat,
        )

        with pytest.raises(SchwabAuthError):
            perform_archive(archive_context)

    assert token_path.read_bytes() == CREDENTIALS

    assert_recovery_protected(archive_context)


def test_recovery_context_must_share_ownership(
    archive_context,
):
    token_path, ownership, recovery = archive_context

    unowned = SchwabTokenOwnership(token_path)

    unrelated_recovery = SchwabTokenRecovery(unowned)

    assert unrelated_recovery.marker_path == recovery.marker_path
    assert not unowned.acquired

    with pytest.raises(SchwabAuthError):
        archive_module.archive_schwab_credentials(
            token_path,
            ownership=ownership,
            recovery=unrelated_recovery,
        )

    assert token_path.read_bytes() == CREDENTIALS

    assert_recovery_protected(archive_context)


def test_failed_archive_can_be_retried_without_overwrite(
    archive_context,
    monkeypatch,
):
    token_path, _, _ = archive_context

    original_sync = archive_module._sync_directory
    calls = []

    def failing_sync(path):
        calls.append(path)

        if len(calls) == 4:
            raise OSError("Synthetic final sync failure")

        original_sync(path)

    with monkeypatch.context() as patch:
        patch.setattr(
            archive_module,
            "_sync_directory",
            failing_sync,
        )

        with pytest.raises(SchwabAuthError):
            perform_archive(archive_context)

    archives = find_archived_credentials(token_path)

    assert len(archives) == 1
    assert archives[0].read_bytes() == CREDENTIALS

    # Retrying archival must not restore uncertain credentials
    # or remove the existing archive.
    assert perform_archive(archive_context) is None

    assert archives[0].read_bytes() == CREDENTIALS

    assert_recovery_protected(archive_context)
