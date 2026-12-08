"""Secure archival of Schwab credentials during operator recovery."""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path

from app.data.providers.schwab_auth_state import (
    SchwabAuthError,
)
from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
)
from app.data.providers.schwab_token_recovery import (
    SchwabTokenRecovery,
)


class SchwabCredentialArchiveError(SchwabAuthError):
    """Raised when credentials cannot be securely archived."""


def _validate_private_file(
    path: Path,
    *,
    description: str,
    allow_missing: bool = False,
) -> bool:
    """Validate a private regular file without following symlinks."""

    try:
        file_stat = path.lstat()

    except FileNotFoundError as exc:
        if allow_missing:
            return False

        raise SchwabCredentialArchiveError(
            f"{description} does not exist."
        ) from exc

    except OSError as exc:
        raise SchwabCredentialArchiveError(
            f"Unable to inspect {description}."
        ) from exc

    if not stat.S_ISREG(file_stat.st_mode):
        raise SchwabCredentialArchiveError(
            f"{description} is not a regular file."
        )

    if file_stat.st_uid != os.geteuid():
        raise SchwabCredentialArchiveError(
            f"{description} has an unexpected owner."
        )

    if file_stat.st_nlink != 1:
        raise SchwabCredentialArchiveError(
            f"{description} has unexpected hard links."
        )

    if stat.S_IMODE(file_stat.st_mode) != 0o600:
        raise SchwabCredentialArchiveError(
            f"{description} must have permissions 600."
        )

    return True


def _sync_private_credential_file(path: Path) -> None:
    """Validate and synchronize the credential inode before relocation."""

    fd: int | None = None

    try:
        fd = os.open(
            path,
            os.O_RDONLY
            | os.O_CLOEXEC
            | os.O_NOFOLLOW
            | os.O_NONBLOCK,
        )

        opened = os.fstat(fd)

        if not stat.S_ISREG(opened.st_mode):
            raise SchwabCredentialArchiveError(
                "Schwab credentials are not a regular file."
            )

        if opened.st_uid != os.geteuid():
            raise SchwabCredentialArchiveError(
                "Schwab credentials have an unexpected owner."
            )

        if opened.st_nlink != 1:
            raise SchwabCredentialArchiveError(
                "Schwab credentials have unexpected hard links."
            )

        if stat.S_IMODE(opened.st_mode) != 0o600:
            raise SchwabCredentialArchiveError(
                "Schwab credentials must have permissions 600."
            )

        current = path.lstat()

        if (
            current.st_dev != opened.st_dev
            or current.st_ino != opened.st_ino
        ):
            raise SchwabCredentialArchiveError(
                "Schwab credential file changed during validation."
            )

        os.fsync(fd)

    except SchwabCredentialArchiveError:
        raise

    except OSError as exc:
        raise SchwabCredentialArchiveError(
            "Unable to synchronize Schwab credentials before archival."
        ) from exc

    finally:
        if fd is not None:
            os.close(fd)


def _sync_directory(path: Path) -> None:
    """Synchronize directory metadata without following symlinks."""

    fd = os.open(
        path,
        os.O_RDONLY
        | os.O_DIRECTORY
        | os.O_CLOEXEC
        | os.O_NOFOLLOW,
    )

    try:
        os.fsync(fd)

    finally:
        os.close(fd)


def archive_schwab_credentials(
    token_path: Path,
    *,
    ownership: SchwabTokenOwnership,
    recovery: SchwabTokenRecovery,
) -> Path | None:
    """
    Relocate existing credentials into a unique private archive.

    Exclusive ownership and a valid recovery marker must already
    exist. Neither is released or removed by this operation.

    Return the archived credential path, or None if no active
    credential file exists.
    """

    if not isinstance(ownership, SchwabTokenOwnership):
        raise SchwabCredentialArchiveError(
            "Invalid Schwab token ownership."
        )

    if not isinstance(recovery, SchwabTokenRecovery):
        raise SchwabCredentialArchiveError(
            "Invalid Schwab recovery context."
        )

    recovery.require_ownership(ownership)
    ownership.require_owned()

    path = Path(token_path).absolute()

    expected_lock_path = path.with_name(
        path.name + ".lock"
    )

    expected_marker_path = path.with_name(
        path.name + ".recovery"
    )

    if ownership.lock_path != expected_lock_path:
        raise SchwabCredentialArchiveError(
            "Credential path does not match token ownership."
        )

    if recovery.marker_path != expected_marker_path:
        raise SchwabCredentialArchiveError(
            "Credential path does not match recovery state."
        )

    _validate_private_file(
        recovery.marker_path,
        description="Schwab recovery marker",
    )

    token_exists = _validate_private_file(
        path,
        description="Schwab credential file",
        allow_missing=True,
    )

    if not token_exists:
        return None

    _sync_private_credential_file(path)

    archive_directory: Path | None = None
    relocated = False

    try:
        archive_directory = Path(
            tempfile.mkdtemp(
                prefix=".schwab-credential-archive-",
                dir=path.parent,
            )
        )

        os.chmod(
            archive_directory,
            0o700,
        )

        directory_stat = archive_directory.lstat()

        if (
            not stat.S_ISDIR(directory_stat.st_mode)
            or directory_stat.st_uid != os.geteuid()
            or stat.S_IMODE(directory_stat.st_mode) != 0o700
        ):
            raise SchwabCredentialArchiveError(
                "Unable to establish a private credential archive."
            )

        archived_path = archive_directory / path.name

        # Establish the archive directory before relocating
        # the active credential file.
        _sync_directory(archive_directory)
        _sync_directory(path.parent)

        ownership.require_owned()

        _validate_private_file(
            recovery.marker_path,
            description="Schwab recovery marker",
        )

        _validate_private_file(
            path,
            description="Schwab credential file",
        )

        # The destination is inside a newly created private
        # directory on the same filesystem.
        os.rename(
            path,
            archived_path,
        )

        relocated = True

        _validate_private_file(
            archived_path,
            description="Archived Schwab credential file",
        )

        # Persist both sides of the directory relocation.
        _sync_directory(archive_directory)
        _sync_directory(path.parent)

        return archived_path

    except SchwabCredentialArchiveError:
        raise

    except OSError as exc:
        raise SchwabCredentialArchiveError(
            "Unable to complete secure Schwab credential archival. "
            "Recovery protection remains active."
        ) from exc

    finally:
        if archive_directory is not None and not relocated:
            try:
                archive_directory.rmdir()

            except OSError:
                # Never recursively delete an uncertain archive.
                pass
