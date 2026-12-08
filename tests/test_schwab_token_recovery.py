"""Regression tests for durable Schwab recovery markers."""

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
    SchwabTokenRecoveryError,
)


@pytest.fixture
def token_path(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)

    return directory / "schwab-token.json"


@pytest.fixture
def recovery(token_path):
    with SchwabTokenOwnership(token_path) as ownership:
        yield SchwabTokenRecovery(ownership)


def test_clean_storage_allows_authentication(recovery):
    recovery.require_clean()

    assert not recovery.marker_path.exists()


def test_marker_path_is_separate_from_token(
    recovery,
    token_path,
):
    assert recovery.marker_path == token_path.with_name(
        "schwab-token.json.recovery"
    )


def test_begin_creates_private_marker(recovery):
    recovery.begin()

    assert recovery.marker_path.is_file()

    assert stat.S_IMODE(
        recovery.marker_path.stat().st_mode
    ) == 0o600

    assert recovery.marker_path.read_bytes() == b""


def test_existing_marker_blocks_authentication(recovery):
    recovery.begin()

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.require_clean()


def test_duplicate_begin_is_rejected(recovery):
    recovery.begin()

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.begin()

    assert recovery.marker_path.exists()


def test_successful_completion_removes_marker(recovery):
    recovery.begin()
    recovery.complete()

    assert not recovery.marker_path.exists()

    recovery.require_clean()


def test_completion_without_marker_is_rejected(recovery):
    with pytest.raises(SchwabTokenRecoveryError):
        recovery.complete()


def test_marker_survives_ownership_release(token_path):
    with SchwabTokenOwnership(token_path) as first:
        recovery = SchwabTokenRecovery(first)
        recovery.begin()

    with SchwabTokenOwnership(token_path) as second:
        replacement = SchwabTokenRecovery(second)

        with pytest.raises(SchwabTokenRecoveryError):
            replacement.require_clean()


@pytest.mark.parametrize(
    "operation",
    ["begin", "complete", "require_clean"],
)
def test_operations_require_ownership(
    token_path,
    operation,
):
    ownership = SchwabTokenOwnership(token_path)

    recovery = SchwabTokenRecovery(ownership)

    with pytest.raises(SchwabAuthError):
        getattr(recovery, operation)()


def test_directory_sync_failure_retains_marker(
    recovery,
    monkeypatch,
):
    monkeypatch.setattr(
        recovery,
        "_sync_directory",
        Mock(side_effect=OSError("Synthetic sync failure")),
    )

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.begin()

    assert recovery.marker_path.exists()

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.require_clean()


def test_marker_file_sync_failure_retains_marker(
    recovery,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.data.providers.schwab_token_recovery.os.fsync",
        Mock(side_effect=OSError("Synthetic sync failure")),
    )

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.begin()

    assert recovery.marker_path.exists()


def test_marker_creation_failure_blocks_begin(
    recovery,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.data.providers.schwab_token_recovery.os.open",
        Mock(side_effect=OSError("Synthetic open failure")),
    )

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.begin()


def test_symlink_marker_blocks_authentication(
    recovery,
    tmp_path,
):
    target = tmp_path / "target"
    target.write_text("unchanged")

    recovery.marker_path.symlink_to(target)

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.require_clean()

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.begin()

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.complete()

    assert target.read_text() == "unchanged"


def test_dangling_symlink_blocks_authentication(
    recovery,
    tmp_path,
):
    recovery.marker_path.symlink_to(
        tmp_path / "missing"
    )

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.require_clean()


def test_directory_marker_blocks_authentication(recovery):
    recovery.marker_path.mkdir()

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.require_clean()

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.complete()


def test_insecure_marker_cannot_be_completed(recovery):
    recovery.begin()

    recovery.marker_path.chmod(0o644)

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.complete()

    assert recovery.marker_path.exists()


def test_hard_linked_marker_cannot_be_completed(
    recovery,
    tmp_path,
):
    recovery.begin()

    alias = tmp_path / "marker-alias"
    alias.hardlink_to(recovery.marker_path)

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.complete()

    assert recovery.marker_path.exists()


def test_completion_sync_failure_is_reported(
    recovery,
    monkeypatch,
):
    recovery.begin()

    monkeypatch.setattr(
        recovery,
        "_sync_directory",
        Mock(side_effect=OSError("Synthetic sync failure")),
    )

    with pytest.raises(SchwabTokenRecoveryError):
        recovery.complete()


def test_multiple_successful_transactions(recovery):
    for _ in range(3):
        recovery.begin()

        with pytest.raises(SchwabTokenRecoveryError):
            recovery.require_clean()

        recovery.complete()
        recovery.require_clean()
