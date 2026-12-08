"""Controlled operator recovery for Schwab OAuth credentials."""

from __future__ import annotations

from pathlib import Path

from app.data.providers.schwab_auth_state import SchwabAuthError
from app.data.providers.schwab_credential_archive import (
    archive_schwab_credentials,
)
from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
)
from app.data.providers.schwab_token_recovery import (
    SchwabTokenRecovery,
)


def recover_schwab_credentials(
    token_path: Path,
) -> Path | None:
    """
    Establish recovery protection and archive existing credentials.

    Never initiate OAuth login or remove an existing recovery marker.
    """

    path = Path(token_path).expanduser().absolute()

    ownership = SchwabTokenOwnership(path)
    ownership.acquire()

    try:
        recovery = SchwabTokenRecovery(ownership)

        try:
            recovery.marker_path.lstat()

        except FileNotFoundError:
            recovery.begin()

        except OSError as exc:
            raise SchwabAuthError(
                "Unable to inspect Schwab recovery state."
            ) from exc

        return archive_schwab_credentials(
            path,
            ownership=ownership,
            recovery=recovery,
        )

    finally:
        ownership.release()
