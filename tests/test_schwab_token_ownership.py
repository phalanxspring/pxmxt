
"""Verify exclusive Schwab token storage ownership."""

import os
import stat
import subprocess
import sys

import pytest

from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
    SchwabTokenOwnershipError,
)


@pytest.fixture
def token_path(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)

    return directory / "schwab-token.json"


def test_initial_state_is_unowned(token_path):
    ownership = SchwabTokenOwnership(token_path)

    assert not ownership.acquired

    with pytest.raises(SchwabTokenOwnershipError):
        ownership.require_owned()


def test_acquisition_creates_private_lock(token_path):
    with SchwabTokenOwnership(token_path) as ownership:
        assert ownership.acquired
        ownership.require_owned()

        assert ownership.lock_path.is_file()

        assert stat.S_IMODE(
            ownership.lock_path.stat().st_mode
        ) == 0o600

        assert not token_path.exists()

    assert not ownership.acquired


def test_acquisition_is_idempotent(token_path):
    with SchwabTokenOwnership(token_path) as ownership:
        ownership.acquire()
        ownership.acquire()

        assert ownership.acquired

    assert not ownership.acquired


def test_competing_owner_is_rejected(token_path):
    first = SchwabTokenOwnership(token_path)
    second = SchwabTokenOwnership(token_path)

    with first:
        with pytest.raises(SchwabTokenOwnershipError):
            second.acquire()

        assert first.acquired
        assert not second.acquired


def test_ownership_can_be_reacquired(token_path):
    first = SchwabTokenOwnership(token_path)
    second = SchwabTokenOwnership(token_path)

    with first:
        assert first.acquired

    with second:
        assert second.acquired


def test_release_preserves_lock_file(token_path):
    with SchwabTokenOwnership(token_path) as ownership:
        inode = ownership.lock_path.stat().st_ino

    assert ownership.lock_path.exists()

    with SchwabTokenOwnership(token_path) as second:
        assert second.lock_path.stat().st_ino == inode


def test_release_is_idempotent(token_path):
    ownership = SchwabTokenOwnership(token_path)

    ownership.acquire()
    ownership.release()
    ownership.release()

    assert not ownership.acquired


def test_context_releases_after_exception(token_path):
    ownership = SchwabTokenOwnership(token_path)

    with pytest.raises(RuntimeError):
        with ownership:
            raise RuntimeError("Synthetic failure.")

    assert not ownership.acquired

    with SchwabTokenOwnership(token_path) as second:
        assert second.acquired


def test_insecure_directory_is_rejected(token_path):
    token_path.parent.chmod(0o755)

    with pytest.raises(SchwabTokenOwnershipError):
        SchwabTokenOwnership(token_path).acquire()


def test_insecure_lock_permissions_are_rejected(token_path):
    ownership = SchwabTokenOwnership(token_path)

    ownership.lock_path.touch()
    ownership.lock_path.chmod(0o644)

    with pytest.raises(SchwabTokenOwnershipError):
        ownership.acquire()


def test_symbolic_link_is_rejected(token_path):
    ownership = SchwabTokenOwnership(token_path)

    target = token_path.parent / "target"
    target.write_text("unchanged", encoding="utf-8")
    target.chmod(0o600)

    ownership.lock_path.symlink_to(target)

    with pytest.raises(SchwabTokenOwnershipError):
        ownership.acquire()

    assert target.read_text(
        encoding="utf-8"
    ) == "unchanged"


def test_hard_link_is_rejected(token_path):
    ownership = SchwabTokenOwnership(token_path)

    target = token_path.parent / "target"
    target.touch(mode=0o600)

    os.link(target, ownership.lock_path)

    with pytest.raises(SchwabTokenOwnershipError):
        ownership.acquire()


def test_directory_lock_path_is_rejected(token_path):
    ownership = SchwabTokenOwnership(token_path)

    ownership.lock_path.mkdir(mode=0o700)

    with pytest.raises(SchwabTokenOwnershipError):
        ownership.acquire()


def test_fifo_lock_path_is_rejected(token_path):
    ownership = SchwabTokenOwnership(token_path)

    os.mkfifo(ownership.lock_path, mode=0o600)

    with pytest.raises(SchwabTokenOwnershipError):
        ownership.acquire()


def test_token_replacement_does_not_release_lock(token_path):
    token_path.write_text("original", encoding="utf-8")

    with SchwabTokenOwnership(token_path):
        replacement = token_path.parent / "replacement"

        replacement.write_text(
            "updated",
            encoding="utf-8",
        )

        os.replace(replacement, token_path)

        with pytest.raises(SchwabTokenOwnershipError):
            SchwabTokenOwnership(token_path).acquire()

    assert token_path.read_text(
        encoding="utf-8"
    ) == "updated"


CHILD_PROGRAM = """
import sys
from pathlib import Path

from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
    SchwabTokenOwnershipError,
)

ownership = SchwabTokenOwnership(Path(sys.argv[1]))

try:
    ownership.acquire()
except SchwabTokenOwnershipError:
    sys.exit(23)

print("ACQUIRED", flush=True)
ownership.release()
"""


def run_competing_process(token_path):
    return subprocess.run(
        [
            sys.executable,
            "-c",
            CHILD_PROGRAM,
            str(token_path),
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


def test_separate_process_cannot_acquire_owned_token(token_path):
    with SchwabTokenOwnership(token_path):
        result = run_competing_process(token_path)

        assert result.returncode == 23, result.stderr
        assert "ACQUIRED" not in result.stdout


def test_separate_process_can_acquire_released_token(token_path):
    with SchwabTokenOwnership(token_path):
        pass

    result = run_competing_process(token_path)

    assert result.returncode == 0, result.stderr
    assert "ACQUIRED" in result.stdout


def test_process_exit_releases_ownership(token_path):
    program = """
import os
import sys
from pathlib import Path

from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
)

ownership = SchwabTokenOwnership(Path(sys.argv[1]))
ownership.acquire()

# Exit without explicit release.
os._exit(0)
"""

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            program,
            str(token_path),
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.returncode == 0, result.stderr

    with SchwabTokenOwnership(token_path) as ownership:
        assert ownership.acquired


def test_different_token_paths_are_independent(token_path):
    second_path = token_path.with_name("second-token.json")

    with SchwabTokenOwnership(token_path) as first:
        with SchwabTokenOwnership(second_path) as second:
            assert first.acquired
            assert second.acquired
