"""Verify stored and initial OAuth credential boundaries."""

from time import time
from unittest.mock import Mock

import pytest

from app.data.providers import schwab_auth
from app.data.providers.schwab_auth import (
    SchwabAuthError,
    SchwabOAuthSettings,
    clear_schwab_client_cache,
    get_schwab_client,
    login_schwab,
)
from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
)

from tests.support.schwab_credentials import (
    make_schwab_credentials,
)


MISSING = object()


@pytest.fixture
def credential_environment(monkeypatch, tmp_path):
    token_path = (
        tmp_path / "private" / "schwab-token.json"
    )

    monkeypatch.setenv(
        "SCHWAB_API_KEY",
        "synthetic-api-key",
    )

    monkeypatch.setenv(
        "SCHWAB_APP_SECRET",
        "synthetic-app-secret",
    )

    monkeypatch.setenv(
        "SCHWAB_CALLBACK_URL",
        "https://127.0.0.1:8182",
    )

    monkeypatch.setenv(
        "SCHWAB_TOKEN_PATH",
        str(token_path),
    )

    clear_schwab_client_cache()

    settings = SchwabOAuthSettings.from_environment()

    try:
        yield settings

    finally:
        clear_schwab_client_cache()


def replace_field(payload, path, value):
    """Replace or remove a nested credential field."""

    target = payload

    for component in path[:-1]:
        target = target[component]

    if value is MISSING:
        target.pop(path[-1], None)

    else:
        target[path[-1]] = value


INVALID_FIELDS = (
    (("creation_timestamp",), MISSING),
    (("creation_timestamp",), None),
    (("creation_timestamp",), True),
    (("creation_timestamp",), 0),
    (("creation_timestamp",), -1),
    (("creation_timestamp",), "123456"),
    (("creation_timestamp",), 1.5),
    (("creation_timestamp",), 9999999999),

    (("token",), MISSING),
    (("token",), None),
    (("token",), []),
    (("token",), "invalid"),
    (("token",), {}),

    (("token", "access_token"), MISSING),
    (("token", "access_token"), None),
    (("token", "access_token"), ""),
    (("token", "access_token"), " "),
    (("token", "access_token"), "invalid token"),
    (("token", "access_token"), "invalid\n token"),
    (("token", "access_token"), "invalid\x00token"),
    (("token", "access_token"), 123),
    (("token", "access_token"), True),

    (("token", "refresh_token"), MISSING),
    (("token", "refresh_token"), None),
    (("token", "refresh_token"), ""),
    (("token", "refresh_token"), " "),
    (("token", "refresh_token"), "invalid token"),
    (("token", "refresh_token"), 123),
    (("token", "refresh_token"), True),

    (("token", "token_type"), MISSING),
    (("token", "token_type"), None),
    (("token", "token_type"), ""),
    (("token", "token_type"), "Basic"),
    (("token", "token_type"), 123),

    (("token", "expires_at"), MISSING),
    (("token", "expires_at"), None),
    (("token", "expires_at"), True),
    (("token", "expires_at"), 0),
    (("token", "expires_at"), -1),
    (("token", "expires_at"), "1800000000"),
    (("token", "expires_at"), 1800000000.5),

    (("token", "expires_in"), None),
    (("token", "expires_in"), True),
    (("token", "expires_in"), 0),
    (("token", "expires_in"), -1),
    (("token", "expires_in"), "1800"),
    (("token", "expires_in"), 1800.5),
)


@pytest.mark.parametrize(
    ("path", "value"),
    INVALID_FIELDS,
)
def test_invalid_stored_credentials_block_sdk(
    credential_environment,
    monkeypatch,
    path,
    value,
):
    settings = credential_environment

    payload = make_schwab_credentials()

    replace_field(payload, path, value)

    schwab_auth._write_token(settings, payload)

    original_bytes = settings.token_path.read_bytes()

    def fake_factory(
        api_key,
        app_secret,
        token_read_func,
        token_write_func,
        **kwargs,
    ):
        token_read_func()
        return Mock()

    factory = Mock(side_effect=fake_factory)

    monkeypatch.setattr(
        "schwab.auth.client_from_access_functions",
        factory,
    )

    with pytest.raises(SchwabAuthError):
        get_schwab_client()

    factory.assert_not_called()

    assert schwab_auth._cached_client is None

    assert (
        settings.token_path.read_bytes()
        == original_bytes
    )

    with SchwabTokenOwnership(
        settings.token_path
    ) as competing:
        assert competing.acquired


@pytest.mark.parametrize(
    "expired",
    [False, True],
)
@pytest.mark.parametrize(
    "include_lifetime",
    [False, True],
)
def test_valid_stored_credentials_load(
    credential_environment,
    monkeypatch,
    expired,
    include_lifetime,
):
    settings = credential_environment

    payload = make_schwab_credentials(
        expired=expired,
    )

    if not include_lifetime:
        payload["token"].pop("expires_in")

    schwab_auth._write_token(settings, payload)

    client = Mock()

    def fake_factory(
        api_key,
        app_secret,
        token_read_func,
        token_write_func,
        **kwargs,
    ):
        assert token_read_func() == payload

        return client

    factory = Mock(side_effect=fake_factory)

    monkeypatch.setattr(
        "schwab.auth.client_from_access_functions",
        factory,
    )

    assert get_schwab_client() is client

    assert get_schwab_client() is client

    factory.assert_called_once()


@pytest.mark.parametrize(
    ("path", "value"),
    INVALID_FIELDS,
)
def test_invalid_initial_credentials_are_not_persisted(
    credential_environment,
    monkeypatch,
    path,
    value,
):
    settings = credential_environment

    payload = make_schwab_credentials()

    replace_field(payload, path, value)

    def fake_login(*args, **kwargs):
        kwargs["token_write_func"](payload)

        return Mock()

    monkeypatch.setattr(
        "schwab.auth.client_from_login_flow",
        fake_login,
    )

    writer = Mock(
        wraps=schwab_auth._write_token,
    )

    monkeypatch.setattr(
        schwab_auth,
        "_write_token",
        writer,
    )

    with pytest.raises(SchwabAuthError):
        login_schwab()

    writer.assert_not_called()

    assert not settings.token_path.exists()

    assert schwab_auth._cached_client is None

    with SchwabTokenOwnership(
        settings.token_path
    ) as competing:
        assert competing.acquired


@pytest.mark.parametrize(
    "expiration_offset",
    [-3600, -1, 0, 60, 86400],
)
def test_invalid_initial_expiration_is_rejected(
    credential_environment,
    monkeypatch,
    expiration_offset,
):
    settings = credential_environment

    payload = make_schwab_credentials()

    payload["token"]["expires_at"] = (
        int(time()) + expiration_offset
    )

    def fake_login(*args, **kwargs):
        kwargs["token_write_func"](payload)

        return Mock()

    monkeypatch.setattr(
        "schwab.auth.client_from_login_flow",
        fake_login,
    )

    with pytest.raises(SchwabAuthError):
        login_schwab()

    assert not settings.token_path.exists()

    assert schwab_auth._cached_client is None


def test_initial_credentials_require_lifetime(
    credential_environment,
    monkeypatch,
):
    settings = credential_environment

    payload = make_schwab_credentials()

    payload["token"].pop("expires_in")

    def fake_login(*args, **kwargs):
        kwargs["token_write_func"](payload)

        return Mock()

    monkeypatch.setattr(
        "schwab.auth.client_from_login_flow",
        fake_login,
    )

    with pytest.raises(SchwabAuthError):
        login_schwab()

    assert not settings.token_path.exists()

    assert schwab_auth._cached_client is None


def test_valid_initial_credentials_are_persisted(
    credential_environment,
    monkeypatch,
):
    settings = credential_environment

    payload = make_schwab_credentials()

    payload["creation_timestamp"] = int(time())

    client = Mock()

    def fake_login(*args, **kwargs):
        kwargs["token_write_func"](payload)

        return client

    monkeypatch.setattr(
        "schwab.auth.client_from_login_flow",
        fake_login,
    )

    assert login_schwab() is client

    assert get_schwab_client() is client

    assert schwab_auth._read_token(settings) == payload

    recovery_path = settings.token_path.with_name(
        settings.token_path.name + ".recovery"
    )

    assert not recovery_path.exists()
