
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


load_dotenv()


class SchwabAuthError(RuntimeError):
    """Raised when Schwab OAuth configuration or authentication fails."""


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


def get_schwab_client() -> Any:
    """
    Return a cached authenticated Schwab client.

    Uses secure token access and does not launch interactive login.
    """
    global _cached_client, _cached_settings

    settings = SchwabOAuthSettings.from_environment()

    with _client_lock:
        if (
            _cached_client is not None
            and _cached_settings == settings
        ):
            return _cached_client

        if not settings.token_path.is_file():
            raise SchwabAuthError(
                "Schwab OAuth token file does not exist. "
                "Run the explicit Schwab login command first."
            )

        _prepare_token_storage(settings)

        try:
            from schwab import auth

            client = auth.client_from_access_functions(
                settings.api_key,
                settings.app_secret,
                lambda: _read_token(settings),
                lambda token, *args, **kwargs: _write_token(
                    settings, token
                ),
                enforce_enums=False,
            )

        except Exception as exc:
            raise SchwabAuthError(
                "Unable to load the authenticated Schwab client. "
                "The token may be invalid or expired."
            ) from exc

        _cached_client = client
        _cached_settings = settings

        return client


def login_schwab() -> Any:
    """
    Explicitly launch the initial interactive Schwab OAuth login.

    Refuses to overwrite an existing token file.
    """
    global _cached_client, _cached_settings

    settings = SchwabOAuthSettings.from_environment()

    with _client_lock:
        _prepare_token_storage(settings)

        if settings.token_path.exists():
            raise SchwabAuthError(
                "A Schwab token file already exists. "
                "Back it up or move it before starting a new login."
            )

        try:
            from schwab import auth

            client = auth.client_from_login_flow(
                settings.api_key,
                settings.app_secret,
                settings.callback_url,
                str(settings.token_path),
                enforce_enums=False,
                token_write_func=lambda token, *args, **kwargs: (
                    _write_token(settings, token)
                ),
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

        _cached_client = client
        _cached_settings = settings

        return client


def clear_schwab_client_cache() -> None:
    """Clear the cached client for controlled reauthentication or tests."""
    global _cached_client, _cached_settings

    with _client_lock:
        _cached_client = None
        _cached_settings = None
