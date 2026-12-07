
import json
import os
import stat

import pytest

from app.data.providers import schwab_auth
from app.data.providers.schwab_auth import (
    SchwabAuthError,
    SchwabOAuthSettings,
    clear_schwab_client_cache,
    get_schwab_client,
    login_schwab,
)


@pytest.fixture
def oauth_environment(monkeypatch, tmp_path):
    token_path = tmp_path / "private" / "schwab-token.json"

    monkeypatch.setenv("SCHWAB_API_KEY", "test-api-key")
    monkeypatch.setenv("SCHWAB_APP_SECRET", "test-app-secret")
    monkeypatch.setenv(
        "SCHWAB_CALLBACK_URL",
        "https://127.0.0.1:8182/callback",
    )
    monkeypatch.setenv("SCHWAB_TOKEN_PATH", str(token_path))

    clear_schwab_client_cache()

    yield token_path

    clear_schwab_client_cache()


def test_settings_load_from_environment(oauth_environment):
    settings = SchwabOAuthSettings.from_environment()

    assert settings.api_key == "test-api-key"
    assert settings.app_secret == "test-app-secret"
    assert settings.callback_url == "https://127.0.0.1:8182/callback"
    assert settings.token_path == oauth_environment


def test_settings_reject_missing_credentials(monkeypatch):
    for name in (
        "SCHWAB_API_KEY",
        "SCHWAB_APP_SECRET",
        "SCHWAB_CALLBACK_URL",
    ):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(SchwabAuthError, match="Missing Schwab configuration"):
        SchwabOAuthSettings.from_environment()


@pytest.mark.parametrize(
    "callback_url",
    [
        "",
        "not-a-url",
        "ftp://example.com/callback",
        "https://user:password@example.com/callback",
    ],
)
def test_settings_reject_invalid_callback_url(
    oauth_environment,
    monkeypatch,
    callback_url,
):
    monkeypatch.setenv("SCHWAB_CALLBACK_URL", callback_url)

    with pytest.raises(SchwabAuthError, match="SCHWAB_CALLBACK_URL"):
        SchwabOAuthSettings.from_environment()


def test_settings_reject_empty_token_path(
    oauth_environment,
    monkeypatch,
):
    monkeypatch.setenv("SCHWAB_TOKEN_PATH", "")

    with pytest.raises(SchwabAuthError, match="SCHWAB_TOKEN_PATH"):
        SchwabOAuthSettings.from_environment()


def test_token_storage_uses_restrictive_permissions(oauth_environment):
    settings = SchwabOAuthSettings.from_environment()

    schwab_auth._prepare_token_storage(settings)

    assert stat.S_IMODE(settings.token_path.parent.stat().st_mode) == 0o700

def test_token_storage_rejects_existing_insecure_directory(
    oauth_environment,
):
    settings = SchwabOAuthSettings.from_environment()
    settings.token_path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(settings.token_path.parent, 0o755)

    with pytest.raises(
        SchwabAuthError,
        match="accessible to other users",
    ):
        schwab_auth._prepare_token_storage(settings)

    assert stat.S_IMODE(settings.token_path.parent.stat().st_mode) == 0o755

def test_secure_token_writer_and_reader(oauth_environment):
    settings = SchwabOAuthSettings.from_environment()
    token = {
        "access_token": "fake-access-token",
        "refresh_token": "fake-refresh-token",
    }

    schwab_auth._write_token(settings, token)

    assert settings.token_path.is_file()
    assert stat.S_IMODE(settings.token_path.stat().st_mode) == 0o600
    assert schwab_auth._read_token(settings) == token

    leftovers = list(settings.token_path.parent.glob(".schwab-token-*.tmp"))
    assert leftovers == []


def test_token_reader_rejects_invalid_json(oauth_environment):
    settings = SchwabOAuthSettings.from_environment()
    schwab_auth._prepare_token_storage(settings)
    settings.token_path.write_text("{invalid", encoding="utf-8")

    with pytest.raises(SchwabAuthError, match="Unable to read"):
        schwab_auth._read_token(settings)


def test_token_reader_rejects_non_object_json(oauth_environment):
    settings = SchwabOAuthSettings.from_environment()
    schwab_auth._prepare_token_storage(settings)
    settings.token_path.write_text("[]", encoding="utf-8")

    with pytest.raises(SchwabAuthError, match="JSON object"):
        schwab_auth._read_token(settings)


def test_token_path_rejects_symbolic_link(oauth_environment, tmp_path):
    settings = SchwabOAuthSettings.from_environment()
    target = tmp_path / "target.json"
    target.write_text("{}", encoding="utf-8")

    settings.token_path.parent.mkdir(parents=True, exist_ok=True)
    settings.token_path.symlink_to(target)

    with pytest.raises(SchwabAuthError, match="symbolic link"):
        schwab_auth._prepare_token_storage(settings)


def test_get_client_requires_existing_token(oauth_environment):
    with pytest.raises(SchwabAuthError, match="does not exist"):
        get_schwab_client()


def test_get_client_uses_secure_factory_and_caches(
    oauth_environment,
    monkeypatch,
):
    settings = SchwabOAuthSettings.from_environment()
    schwab_auth._write_token(settings, {"access_token": "fake"})
    expected_client = object()
    calls = []

    def fake_factory(
        api_key,
        app_secret,
        token_read_func,
        token_write_func,
        **kwargs,
    ):
        calls.append(
            {
                "api_key": api_key,
                "app_secret": app_secret,
                "token": token_read_func(),
                "kwargs": kwargs,
            }
        )
        return expected_client

    monkeypatch.setattr(
        "schwab.auth.client_from_access_functions",
        fake_factory,
    )

    first = get_schwab_client()
    second = get_schwab_client()

    assert first is expected_client
    assert second is expected_client
    assert len(calls) == 1
    assert calls[0]["api_key"] == "test-api-key"
    assert calls[0]["app_secret"] == "test-app-secret"
    assert calls[0]["token"] == {"access_token": "fake"}
    assert calls[0]["kwargs"]["enforce_enums"] is False


def test_clear_client_cache_recreates_client(
    oauth_environment,
    monkeypatch,
):
    settings = SchwabOAuthSettings.from_environment()
    schwab_auth._write_token(settings, {"access_token": "fake"})

    clients = [object(), object()]
    calls = []

    def fake_factory(*args, **kwargs):
        calls.append(True)
        return clients[len(calls) - 1]

    monkeypatch.setattr(
        "schwab.auth.client_from_access_functions",
        fake_factory,
    )

    first = get_schwab_client()
    clear_schwab_client_cache()
    second = get_schwab_client()

    assert first is clients[0]
    assert second is clients[1]
    assert len(calls) == 2


def test_login_uses_secure_token_writer(
    oauth_environment,
    monkeypatch,
):
    expected_client = object()
    calls = []

    def fake_login(
        api_key,
        app_secret,
        callback_url,
        token_path,
        **kwargs,
    ):
        calls.append(
            {
                "api_key": api_key,
                "app_secret": app_secret,
                "callback_url": callback_url,
                "token_path": token_path,
                "kwargs": kwargs,
            }
        )
        kwargs["token_write_func"](
            {"access_token": "fake-access-token"}
        )
        return expected_client

    monkeypatch.setattr(
        "schwab.auth.client_from_login_flow",
        fake_login,
    )

    client = login_schwab()
    settings = SchwabOAuthSettings.from_environment()

    assert client is expected_client
    assert settings.token_path.is_file()
    assert stat.S_IMODE(settings.token_path.stat().st_mode) == 0o600
    assert schwab_auth._read_token(settings) == {
        "access_token": "fake-access-token"
    }

    assert calls[0]["api_key"] == "test-api-key"
    assert calls[0]["app_secret"] == "test-app-secret"
    assert calls[0]["kwargs"]["enforce_enums"] is False
    assert calls[0]["kwargs"]["interactive"] is True


def test_login_refuses_to_overwrite_existing_token(
    oauth_environment,
):
    settings = SchwabOAuthSettings.from_environment()
    schwab_auth._write_token(settings, {"access_token": "existing"})

    with pytest.raises(SchwabAuthError, match="already exists"):
        login_schwab()


def test_login_failure_does_not_cache_client(
    oauth_environment,
    monkeypatch,
):
    def fake_login(*args, **kwargs):
        raise RuntimeError("simulated OAuth failure")

    monkeypatch.setattr(
        "schwab.auth.client_from_login_flow",
        fake_login,
    )

    with pytest.raises(SchwabAuthError, match="login failed"):
        login_schwab()

    assert schwab_auth._cached_client is None
