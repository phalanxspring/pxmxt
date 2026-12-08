"""Durable recovery protection for Schwab OAuth credentials."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from app.data.providers.schwab_auth_state import (
    SchwabAuthError,
)
from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
)


class SchwabTokenRecoveryError(SchwabAuthError):
    """Raised when credential recovery is required."""


class SchwabTokenRecovery:
    """Manage a durable OAuth transaction recovery marker."""

    def __init__(
        self,
        ownership: SchwabTokenOwnership,
    ) -> None:
        self._ownership = ownership

        lock_path = ownership.lock_path

        token_name = lock_path.name.removesuffix(".lock")

        self._marker_path = lock_path.with_name(
            token_name + ".recovery"
        )

    @property
    def marker_path(self) -> Path:
        return self._marker_path

    def require_ownership(
        self,
        ownership: SchwabTokenOwnership,
    ) -> None:
        """Require the exact ownership instance bound to this recovery."""

        if ownership is not self._ownership:
            raise SchwabTokenRecoveryError(
                "Schwab recovery context does not share "
                "the exact token ownership instance."
            )

        self._ownership.require_owned()

    def _sync_directory(self) -> None:
        fd = os.open(
            self._marker_path.parent,
            os.O_RDONLY
            | os.O_DIRECTORY
            | os.O_CLOEXEC
            | os.O_NOFOLLOW,
        )

        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def has_pending(self) -> bool:
        """Check for a valid existing recovery transaction."""

        self._ownership.require_owned()

        try:
            marker_stat = self._marker_path.lstat()

        except FileNotFoundError:
            return False

        except OSError as exc:
            raise SchwabTokenRecoveryError(
                "Unable to inspect Schwab recovery state."
            ) from exc

        self._validate_marker(marker_stat)

        return True

    def _validate_marker(self, marker_stat) -> None:
        """Validate recovery marker ownership and permissions."""

        if not stat.S_ISREG(marker_stat.st_mode):
            raise SchwabTokenRecoveryError(
                "Invalid Schwab recovery marker."
            )

        if marker_stat.st_uid != os.geteuid():
            raise SchwabTokenRecoveryError(
                "Schwab recovery marker has an unexpected owner."
            )

        if marker_stat.st_nlink != 1:
            raise SchwabTokenRecoveryError(
                "Schwab recovery marker has unexpected hard links."
            )

        if stat.S_IMODE(marker_stat.st_mode) != 0o600:
            raise SchwabTokenRecoveryError(
                "Schwab recovery marker has invalid permissions."
            )

    def require_pending(self) -> None:
        """Require a valid existing recovery transaction."""

        if not self.has_pending():
            raise SchwabTokenRecoveryError(
                "No pending Schwab recovery transaction exists."
            )

    def require_clean(self) -> None:
        """Reject authentication if recovery is required."""

        if self.has_pending():
            raise SchwabTokenRecoveryError(
                "Schwab credential recovery is required. "
                "An unfinished authentication transaction exists."
            )

    def begin(self) -> None:
        """Durably establish a marker before refreshing."""

        self._ownership.require_owned()
        self.require_clean()

        fd: int | None = None

        try:
            fd = os.open(
                self._marker_path,
                os.O_WRONLY
                | os.O_CREAT
                | os.O_EXCL
                | os.O_NOFOLLOW
                | os.O_CLOEXEC,
                0o600,
            )

            os.fchmod(fd, 0o600)

            os.fsync(fd)

            self._sync_directory()

        except OSError as exc:
            # Never remove an uncertain transaction marker.
            raise SchwabTokenRecoveryError(
                "Unable to establish durable "
                "Schwab recovery protection."
            ) from exc

        finally:
            if fd is not None:
                os.close(fd)

    def complete(self) -> None:
        """Remove the marker after confirmed persistence."""

        self._ownership.require_owned()

        try:
            marker_stat = self._marker_path.lstat()

            if not stat.S_ISREG(marker_stat.st_mode):
                raise SchwabTokenRecoveryError(
                    "Invalid Schwab recovery marker."
                )

            if marker_stat.st_uid != os.geteuid():
                raise SchwabTokenRecoveryError(
                    "Schwab recovery marker has "
                    "an unexpected owner."
                )

            if marker_stat.st_nlink != 1:
                raise SchwabTokenRecoveryError(
                    "Schwab recovery marker has "
                    "unexpected hard links."
                )

            if stat.S_IMODE(marker_stat.st_mode) != 0o600:
                raise SchwabTokenRecoveryError(
                    "Schwab recovery marker has "
                    "invalid permissions."
                )

            self._marker_path.unlink()

            self._sync_directory()

        except SchwabTokenRecoveryError:
            raise

        except OSError as exc:
            raise SchwabTokenRecoveryError(
                "Unable to confirm completion of "
                "the Schwab authentication transaction."
            ) from exc
