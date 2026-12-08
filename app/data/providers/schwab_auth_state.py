"""Authentication safety state for Schwab SDK clients."""

from __future__ import annotations

import os
from threading import Event
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.data.providers.schwab_token_ownership import (
        SchwabTokenOwnership,
    )
    from app.data.providers.schwab_token_recovery import (
        SchwabTokenRecovery,
    )


class SchwabAuthError(RuntimeError):
    """Raised when Schwab OAuth authentication fails."""


class SchwabAuthenticationState:
    """Track whether an authenticated client remains safe to use."""

    def __init__(
        self,
        ownership: SchwabTokenOwnership | None = None,
        recovery: SchwabTokenRecovery | None = None,
    ) -> None:
        self._unsafe = Event()
        self._retired = Event()
        self._ownership = ownership
        self._recovery = recovery
        self._owner_pid = os.getpid()

    @property
    def unsafe(self) -> bool:
        return self._unsafe.is_set()

    @property
    def retired(self) -> bool:
        return self._retired.is_set()

    def invalidate(self) -> None:
        """Permanently invalidate this authentication state."""
        self._unsafe.set()

    def retire(self) -> None:
        """Permanently retire this authentication state."""
        self._retired.set()

    def require_usable(
        self,
        *,
        allow_pending_recovery: bool = False,
    ) -> None:
        """Reject unsafe, retired, or unowned authentication."""

        if self._owner_pid != os.getpid():
            raise SchwabAuthError(
                "Inherited Schwab authentication state "
                "cannot be used in another process."
            )

        if self.retired:
            raise SchwabAuthError(
                "Schwab authentication state has been retired."
            )

        if self.unsafe:
            raise SchwabAuthError(
                "Schwab authentication state is unsafe "
                "following a token persistence failure. "
                "Controlled operator recovery is required."
            )

        if self._ownership is not None:
            self._ownership.require_owned()

        if (
            self._recovery is not None
            and not allow_pending_recovery
        ):
            self._recovery.require_clean()


def require_usable_client(client: object) -> None:
    """Validate authentication state when attached to a client."""

    state = getattr(
        client,
        "_trading_platform_auth_state",
        None,
    )

    if isinstance(state, SchwabAuthenticationState):
        state.require_usable()
