
"""Exclusive process ownership of Schwab token storage."""

from __future__ import annotations

import errno
import fcntl
import os
import stat
from pathlib import Path

from app.data.providers.schwab_auth_state import (
    SchwabAuthError,
)


class SchwabTokenOwnershipError(SchwabAuthError):
    """Raised when exclusive token ownership cannot be established."""


class SchwabTokenOwnership:
    """Hold an exclusive advisory lock for a token storage path."""

    def __init__(self, token_path: Path) -> None:
        self._token_path = Path(token_path).absolute()

        self._lock_path = self._token_path.with_name(
            self._token_path.name + ".lock"
        )

        self._fd: int | None = None
        self._owner_pid: int | None = None

    @property
    def lock_path(self) -> Path:
        return self._lock_path

    @property
    def acquired(self) -> bool:
        return (
            self._fd is not None
            and self._owner_pid == os.getpid()
        )

    def acquire(self) -> None:
        """Acquire exclusive ownership without waiting."""

        if self.acquired:
            return

        if self._fd is not None:
            raise SchwabTokenOwnershipError(
                "Inherited Schwab token ownership "
                "cannot be reused in another process."
            )

        fd: int | None = None

        try:
            parent = self._lock_path.parent

            if parent.is_symlink():
                raise SchwabTokenOwnershipError(
                    "Schwab token directory must not "
                    "be a symbolic link."
                )

            parent_stat = parent.stat()

            if not stat.S_ISDIR(parent_stat.st_mode):
                raise SchwabTokenOwnershipError(
                    "Schwab token storage is not a directory."
                )

            if parent_stat.st_uid != os.geteuid():
                raise SchwabTokenOwnershipError(
                    "Schwab token directory has an "
                    "unexpected owner."
                )

            if stat.S_IMODE(parent_stat.st_mode) & 0o077:
                raise SchwabTokenOwnershipError(
                    "Schwab token directory is not private."
                )

            fd = os.open(
                self._lock_path,
                os.O_RDWR
                | os.O_CREAT
                | os.O_NOFOLLOW
                | os.O_CLOEXEC
                | os.O_NONBLOCK,
                0o600,
            )

            file_stat = os.fstat(fd)

            if not stat.S_ISREG(file_stat.st_mode):
                raise SchwabTokenOwnershipError(
                    "Schwab ownership lock is not "
                    "a regular file."
                )

            if file_stat.st_uid != os.geteuid():
                raise SchwabTokenOwnershipError(
                    "Schwab ownership lock has an "
                    "unexpected owner."
                )

            if file_stat.st_nlink != 1:
                raise SchwabTokenOwnershipError(
                    "Schwab ownership lock has "
                    "unexpected hard links."
                )

            if stat.S_IMODE(file_stat.st_mode) != 0o600:
                raise SchwabTokenOwnershipError(
                    "Schwab ownership lock must have "
                    "permissions 600."
                )

            fcntl.flock(
                fd,
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )

            self._fd = fd
            self._owner_pid = os.getpid()

            fd = None

        except SchwabTokenOwnershipError:
            raise

        except OSError as exc:
            if exc.errno in {
                errno.EACCES,
                errno.EAGAIN,
            }:
                raise SchwabTokenOwnershipError(
                    "Schwab token ownership is unavailable. "
                    "Another process may own the token."
                ) from exc

            raise SchwabTokenOwnershipError(
                "Unable to establish secure "
                "Schwab token ownership."
            ) from exc

        finally:
            if fd is not None:
                os.close(fd)

    def require_owned(self) -> None:
        """Reject operations without current process ownership."""

        if not self.acquired:
            raise SchwabTokenOwnershipError(
                "Current process does not own "
                "Schwab token storage."
            )

    def release(self) -> None:
        """Release ownership without removing the lock file."""

        if self._fd is None:
            return

        fd = self._fd
        owner_pid = self._owner_pid

        self._fd = None
        self._owner_pid = None

        try:
            if owner_pid == os.getpid():
                fcntl.flock(fd, fcntl.LOCK_UN)

        finally:
            os.close(fd)

    def __enter__(self) -> SchwabTokenOwnership:
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ) -> None:
        self.release()
