
from __future__ import annotations

import json
import os
import stat
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Any
from urllib.parse import urlsplit

from dotenv import load_dotenv


from app.data.providers.schwab_auth_state import (
    SchwabAuthError,
    SchwabAuthenticationState,
    require_usable_client,
)
from app.data.providers.schwab_concurrency import (
    schwab_request_lock,
)
from app.data.providers.schwab_credentials import (
    validate_initial_credentials,
    validate_stored_credentials,
)
from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
)
from app.data.providers.schwab_token_recovery import (
    SchwabTokenRecovery,
)
from app.data.providers.schwab_token_validation import (
    validate_refresh_response,
)


load_dotenv()


@dataclass(frozen=True)
class SchwabOAuthSettings:
    api_key: str = field(repr=False)
    app_secret: str = field(repr=False)
    callback_url: str
    token_path: Path

    @classmethod
    def from_environment(cls) -> SchwabOAuthSettings:
        api_key = os.getenv("SCHWAB_API_KEY", "").strip()
        app_secret = os.getenv("SCHWAB_APP_SECRET", "").strip()
        callback_url = os.getenv("SCHWAB_CALLBACK_URL", "").strip()
        token_path_value = os.getenv(
            "SCHWAB_TOKEN_PATH",
            "~/.config/trading-platform/schwab-token.json",
        ).strip()

        missing = [
            name
            for name, value in (
                ("SCHWAB_API_KEY", api_key),
                ("SCHWAB_APP_SECRET", app_secret),
                ("SCHWAB_CALLBACK_URL", callback_url),
            )
            if not value
        ]

        if missing:
            raise SchwabAuthError(
                "Missing Schwab configuration: " + ", ".join(missing)
            )

        parsed = urlsplit(callback_url)

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise SchwabAuthError(
                "SCHWAB_CALLBACK_URL must be a valid HTTP or HTTPS URL."
            )

        if not token_path_value:
            raise SchwabAuthError("SCHWAB_TOKEN_PATH cannot be empty.")

        token_path = Path(token_path_value).expanduser().absolute()

        return cls(
            api_key=api_key,
            app_secret=app_secret,
            callback_url=callback_url,
            token_path=token_path,
        )


_client_lock = Lock()
_cached_client: Any | None = None
_cached_settings: SchwabOAuthSettings | None = None
_cached_state: SchwabAuthenticationState | None = None
_cached_ownership: SchwabTokenOwnership | None = None


def _prepare_token_storage(settings: SchwabOAuthSettings) -> None:
    """Create private token storage and validate its permissions."""
    path = settings.token_path
    parent = path.parent

    if path.is_symlink() or parent.is_symlink():
        raise SchwabAuthError(
            "The Schwab token path and its parent must not be symbolic links."
        )

    try:
        parent_existed = parent.exists()

        parent.mkdir(
            parents=True,
            exist_ok=True,
            mode=0o700,
        )

        if not parent_existed:
            os.chmod(parent, 0o700)
        else:
            parent_mode = stat.S_IMODE(parent.stat().st_mode)
            if parent_mode & 0o077:
                raise SchwabAuthError(
                    "The Schwab token directory is accessible to other users. "
                    "Use a private directory with permissions 700."
                )

        if path.exists():
            if not path.is_file():
                raise SchwabAuthError(
                    "The Schwab token path is not a regular file."
                )
            os.chmod(path, 0o600)

    except SchwabAuthError:
        raise
    except OSError as exc:
        raise SchwabAuthError(
            "Unable to secure Schwab token storage."
        ) from exc


def _read_token(settings: SchwabOAuthSettings) -> dict[str, Any]:
    """Read an existing token file without exposing its contents."""
    _prepare_token_storage(settings)

    try:
        with settings.token_path.open("r", encoding="utf-8") as file:
            token = json.load(file)
    except (OSError, json.JSONDecodeError) as exc:
        raise SchwabAuthError(
            "Unable to read the Schwab token file."
        ) from exc

    if not isinstance(token, dict):
        raise SchwabAuthError(
            "The Schwab token file must contain a JSON object."
        )

    return token


def _write_token(
    settings: SchwabOAuthSettings,
    token: dict[str, Any],
) -> None:
    """Atomically write a token with restrictive permissions."""
    _prepare_token_storage(settings)

    if not isinstance(token, dict):
        raise SchwabAuthError("Invalid Schwab token data.")

    temporary_path: str | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=settings.token_path.parent,
            prefix=".schwab-token-",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = file.name
            os.chmod(temporary_path, 0o600)
            json.dump(token, file)
            file.flush()
            os.fsync(file.fileno())

        os.replace(temporary_path, settings.token_path)
        temporary_path = None

        os.chmod(settings.token_path, 0o600)

        directory_fd = os.open(settings.token_path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)

    except (OSError, TypeError, ValueError) as exc:
        raise SchwabAuthError(
            "Unable to securely save the Schwab token."
        ) from exc

    finally:
        if temporary_path is not None:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass


def _persist_authenticated_token(
    settings: SchwabOAuthSettings,
    state: SchwabAuthenticationState,
    recovery: SchwabTokenRecovery,
    token: dict[str, Any],
    *,
    refresh_pending: bool,
    recovery_pending: bool = False,
) -> None:
    """Persist credentials inside a durable recovery transaction."""

    state.require_usable(
        allow_pending_recovery=(
            refresh_pending or recovery_pending
        ),
    )

    try:
        if not refresh_pending and not recovery_pending:
            recovery.begin()

        if refresh_pending:
            validate_stored_credentials(token)
        else:
            validate_initial_credentials(token)

        _write_token(settings, token)

        recovery.complete()

    except BaseException:
        state.invalidate()
        raise


class _OAuthRecoveryTransaction:
    """Coordinate refresh initiation and credential persistence."""

    def __init__(
        self,
        settings: SchwabOAuthSettings,
        state: SchwabAuthenticationState,
        recovery: SchwabTokenRecovery,
        recovery_pending: bool = False,
    ) -> None:
        self._settings = settings
        self._state = state
        self._recovery = recovery
        self._refresh_pending = False
        self._recovery_pending = recovery_pending

    def before_refresh(self, url, headers, body):
        """Establish recovery protection before network transmission."""

        self._state.require_usable()

        try:
            self._recovery.begin()
            self._refresh_pending = True

        except BaseException:
            self._state.invalidate()
            raise

        return url, headers, body

    def validate_response(self, response):
        """Validate refresh credentials before SDK token mutation."""

        self._state.require_usable(
            allow_pending_recovery=True,
        )

        try:
            if not self._refresh_pending:
                raise SchwabAuthError(
                    "OAuth refresh response has no pending transaction."
                )

            validate_refresh_response(response)

        except BaseException:
            self._state.invalidate()
            raise

        return response

    def persist(self, token, *args, **kwargs):
        """Complete recovery only after successful token persistence."""

        _persist_authenticated_token(
            self._settings,
            self._state,
            self._recovery,
            token,
            refresh_pending=self._refresh_pending,
            recovery_pending=self._recovery_pending,
        )

        self._refresh_pending = False

    def attach(self, client: Any) -> None:
        """Register the refresh hook on an authenticated SDK session."""

        session = getattr(client, "session", None)

        if session is None:
            return

        register_hook = getattr(
            session,
            "register_compliance_hook",
            None,
        )

        if not callable(register_hook):
            raise SchwabAuthError(
                "Schwab OAuth session does not support "
                "refresh recovery protection."
            )

        register_hook(
            "refresh_token_request",
            self.before_refresh,
        )

        register_hook(
            "refresh_token_response",
            self.validate_response,
        )


def _retire_cached_client() -> None:
    """Retire the cached client while lifecycle locks are held."""

    global _cached_client, _cached_settings
    global _cached_state, _cached_ownership

    state = _cached_state
    ownership = _cached_ownership

    if state is not None:
        state.retire()

    _cached_client = None
    _cached_settings = None
    _cached_state = None
    _cached_ownership = None

    if ownership is not None:
        ownership.release()


def _cache_authenticated_client(
    client: Any,
    settings: SchwabOAuthSettings,
    state: SchwabAuthenticationState,
    ownership: SchwabTokenOwnership,
) -> Any:
    """Publish an authenticated client and retain its ownership."""

    global _cached_client, _cached_settings
    global _cached_state, _cached_ownership

    state.require_usable()

    try:
        client._trading_platform_auth_state = state
    except AttributeError:
        # Preserve compatibility with immutable test doubles.
        if type(client) is not object:
            raise

    _cached_client = client
    _cached_settings = settings
    _cached_state = state
    _cached_ownership = ownership

    return client


def get_schwab_client() -> Any:
    """
    Return a cached authenticated Schwab client.

    Retain exclusive token ownership for the cached client.
    Never launch interactive login automatically.
    """

    settings = SchwabOAuthSettings.from_environment()

    with _client_lock:
        if (
            _cached_client is not None
            and _cached_settings == settings
        ):
            if _cached_state is None:
                raise SchwabAuthError(
                    "Cached Schwab authentication state is missing."
                )

            _cached_state.require_usable()
            require_usable_client(_cached_client)

            return _cached_client

        with schwab_request_lock():
            _retire_cached_client()

            _prepare_token_storage(settings)

            ownership = SchwabTokenOwnership(
                settings.token_path
            )

            ownership.acquire()

            recovery = SchwabTokenRecovery(ownership)

            state = SchwabAuthenticationState(
                ownership=ownership,
                recovery=recovery,
            )

            transaction = _OAuthRecoveryTransaction(
                settings,
                state,
                recovery,
            )

            try:
                recovery.require_clean()

                if not settings.token_path.is_file():
                    raise SchwabAuthError(
                        "Schwab OAuth token file does not exist. "
                        "Run the explicit Schwab login command first."
                    )

                stored_token = _read_token(settings)
                validate_stored_credentials(stored_token)

                from schwab import auth

                try:
                    client = auth.client_from_access_functions(
                        settings.api_key,
                        settings.app_secret,
                        lambda: stored_token,
                        transaction.persist,
                        enforce_enums=False,
                    )

                except Exception as exc:
                    raise SchwabAuthError(
                        "Unable to load the authenticated Schwab client. "
                        "The token may be invalid or expired."
                    ) from exc

                transaction.attach(client)

                return _cache_authenticated_client(
                    client,
                    settings,
                    state,
                    ownership,
                )

            except BaseException:
                state.retire()
                ownership.release()
                raise


def login_schwab() -> Any:
    """
    Explicitly launch interactive Schwab OAuth login.

    Require exclusive ownership and refuse to overwrite
    an existing token file.
    """

    settings = SchwabOAuthSettings.from_environment()

    with _client_lock:
        with schwab_request_lock():
            _retire_cached_client()

            _prepare_token_storage(settings)

            ownership = SchwabTokenOwnership(
                settings.token_path
            )

            ownership.acquire()

            recovery = SchwabTokenRecovery(ownership)

            state = SchwabAuthenticationState(
                ownership=ownership,
                recovery=recovery,
            )

            try:
                recovery_pending = recovery.has_pending()

                if recovery_pending and settings.token_path.exists():
                    raise SchwabAuthError(
                        "Schwab credentials must be archived "
                        "before recovery login."
                    )

                if not recovery_pending:
                    recovery.require_clean()

                if settings.token_path.exists():
                    raise SchwabAuthError(
                        "A Schwab token file already exists. "
                        "Back it up or move it before starting a new login."
                    )

                transaction = _OAuthRecoveryTransaction(
                    settings,
                    state,
                    recovery,
                    recovery_pending=recovery_pending,
                )

                from schwab import auth

                try:
                    client = auth.client_from_login_flow(
                        settings.api_key,
                        settings.app_secret,
                        settings.callback_url,
                        str(settings.token_path),
                        enforce_enums=False,
                        token_write_func=transaction.persist,
                        callback_timeout=300,
                        interactive=True,
                    )

                except Exception as exc:
                    raise SchwabAuthError(
                        "Schwab interactive OAuth login failed."
                    ) from exc

                if not settings.token_path.is_file():
                    raise SchwabAuthError(
                        "Schwab login returned without creating a token file."
                    )

                _prepare_token_storage(settings)

                validate_initial_credentials(
                    _read_token(settings)
                )

                transaction.attach(client)

                return _cache_authenticated_client(
                    client,
                    settings,
                    state,
                    ownership,
                )

            except BaseException:
                state.retire()
                ownership.release()
                raise


def clear_schwab_client_cache() -> None:
    """Retire the cached client and release exclusive ownership."""

    with _client_lock:
        with schwab_request_lock():
            _retire_cached_client()


def complete_dashboard_login(context, received_url: str) -> None:
    """Exchange a browser-bound grant. Never persist an unvalidated SDK response."""
    from schwab import auth
    from app.data.providers.schwab_credential_archive import archive_schwab_credentials

    settings = SchwabOAuthSettings.from_environment()
    staged = []
    # The temporary SDK client never performs account or market requests. The
    # normal client loader will own subsequent refreshes and their safety hooks.
    client = auth.client_from_received_url(
        settings.api_key, settings.app_secret, context, received_url,
        token_write_func=staged.append, enforce_enums=False,
    )
    try:
        token, = staged
        validate_initial_credentials(token)
    finally:
        client.session.close()

    with _client_lock, schwab_request_lock():
        _prepare_token_storage(settings)
        _retire_cached_client()
        ownership = SchwabTokenOwnership(settings.token_path)
        ownership.acquire()
        try:
            recovery = SchwabTokenRecovery(ownership)
            state = SchwabAuthenticationState(ownership=ownership, recovery=recovery)
            if not recovery.has_pending():
                recovery.begin()
            archive_schwab_credentials(settings.token_path, ownership=ownership, recovery=recovery)
            _persist_authenticated_token(settings, state, recovery, token,
                                         refresh_pending=False, recovery_pending=True)
        finally:
            ownership.release()
