import base64
import hashlib
import hmac
import json
import time

import httpx
import pytest

from src.chat import config
from src.chat.auth import (
    ApiAuthenticator,
    AuthError,
    DevAuthenticator,
    JwtAuthenticator,
    get_authenticator,
)

SECRET = "test-secret-that-is-at-least-32-characters"


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_jwt(claims=None, secret=SECRET, header=None) -> str:
    """Builds a token the way apps/api's signSessionJwt does."""
    now = int(time.time())
    payload = {"sub": "usr_123", "sid": "ses_1", "jti": "secret", "iat": now, "exp": now + 3600}
    payload.update(claims or {})
    signing_input = b64url(json.dumps(header or {"alg": "HS256", "typ": "JWT"}).encode()) + "." + b64url(
        json.dumps(payload).encode()
    )
    sig = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{b64url(sig)}"


def test_jwt_auth_returns_subject():
    assert JwtAuthenticator(SECRET).authenticate(make_jwt()) == "usr_123"


def test_jwt_auth_matches_a_token_signed_by_apps_api():
    # Produced by apps/api/src/shared/utils/jwt.ts:
    # signSessionJwt({sub: "usr_abc", sid: "ses_xyz", jti: "j"}, SECRET, new Date(4102444800000))
    token = (
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
        "eyJzdWIiOiJ1c3JfYWJjIiwic2lkIjoic2VzX3h5eiIsImp0aSI6ImoiLCJpYXQiOjE3OTY1MDUwODYsImV4cCI6NDEwMjQ0NDgwMH0."
        "rcFrC4ZKtOGDSd6eYKxyWvp3JY0mPBOcTcg8TLF4n1c"
    )
    assert JwtAuthenticator(SECRET).authenticate(token) == "usr_abc"


@pytest.mark.parametrize("token", [
    None,
    "",
    "not-a-jwt",
    "a.b.c",
    make_jwt(secret="some-other-secret-of-thirty-two-chars"),          # forged
    make_jwt({"exp": int(time.time()) - 1}),                           # expired
    make_jwt({"sub": ""}),                                             # no subject
    make_jwt({"sid": None}),                                           # missing claim
    make_jwt({"exp": "never"}),
    make_jwt(header={"alg": "none", "typ": "JWT"}),                    # alg confusion
    make_jwt(header={"alg": "HS512", "typ": "JWT"}),
    make_jwt()[:-2],                                                   # truncated signature
])
def test_jwt_auth_rejects_bad_tokens_as_401(token):
    with pytest.raises(AuthError) as e:
        JwtAuthenticator(SECRET).authenticate(token)
    assert e.value.status_code == 401


def test_jwt_auth_rejects_unsigned_token():
    header = b64url(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    body = b64url(json.dumps({"sub": "usr_1", "sid": "s", "jti": "j", "exp": time.time() + 60}).encode())
    with pytest.raises(AuthError):
        JwtAuthenticator(SECRET).authenticate(f"{header}.{body}.")


def api_auth(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return ApiAuthenticator("http://api.test/", client=client)


def test_api_auth_forwards_token_and_returns_user_id():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"user": {"id": "usr_123", "email": "a@b.c"}, "role": "admin"})

    assert api_auth(handler).authenticate("tok") == "usr_123"
    assert str(seen[0].url) == "http://api.test/v1/me"
    assert seen[0].headers["authorization"] == "Bearer tok"
    assert seen[0].headers["cookie"] == "qi_session=tok"


@pytest.mark.parametrize("status", [401, 403])
def test_api_auth_rejected_token_is_401(status):
    with pytest.raises(AuthError) as e:
        api_auth(lambda _: httpx.Response(status)).authenticate("tok")
    assert e.value.status_code == 401


def test_api_auth_missing_token_skips_the_call():
    def handler(_):
        raise AssertionError("apps/api should not be called without a token")

    with pytest.raises(AuthError) as e:
        api_auth(handler).authenticate(None)
    assert e.value.status_code == 401


@pytest.mark.parametrize("response", [
    httpx.Response(404),                                # route not built yet
    httpx.Response(500),
    httpx.Response(200, json={"id": "usr_123"}),         # wrong shape
    httpx.Response(200, json={"user": {"id": ""}}),
    httpx.Response(200, text="not json"),
])
def test_api_auth_bad_or_missing_service_is_503(response):
    with pytest.raises(AuthError) as e:
        api_auth(lambda _: response).authenticate("tok")
    assert e.value.status_code == 503


def test_api_auth_unreachable_is_503():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(AuthError) as e:
        api_auth(handler).authenticate("tok")
    assert e.value.status_code == 503


def test_dev_auth_uses_token_as_user_id():
    assert DevAuthenticator().authenticate("usr_dev") == "usr_dev"
    with pytest.raises(AuthError):
        DevAuthenticator().authenticate(None)


def test_provider_selection(monkeypatch):
    monkeypatch.setattr(config, "ENV", "production")
    monkeypatch.setattr(config, "AUTH_PROVIDER", "jwt")
    monkeypatch.setattr(config, "AUTH_JWT_SECRET", SECRET)
    auth = get_authenticator()
    assert isinstance(auth, JwtAuthenticator)
    assert isinstance(auth.session_check, ApiAuthenticator)  # sessions are checked by default
    assert auth.session_check.required_permission == "ai:invoke"
    monkeypatch.setattr(config, "AUTH_CHECK_SESSION", False)
    assert get_authenticator().session_check is None
    monkeypatch.setattr(config, "AUTH_PROVIDER", "api")
    assert isinstance(get_authenticator(), ApiAuthenticator)
    monkeypatch.setattr(config, "AUTH_PROVIDER", "nope")
    with pytest.raises(ValueError):
        get_authenticator()


def test_production_is_the_default_env():
    import importlib
    import os

    if "CHAT_ENV" in os.environ:
        pytest.skip("CHAT_ENV is set in this environment")
    fresh = importlib.reload(config)
    try:
        assert fresh.ENV == "production" and not fresh.is_dev()
    finally:
        importlib.reload(config)


def test_dev_auth_only_in_development(monkeypatch):
    monkeypatch.setattr(config, "AUTH_PROVIDER", "dev")
    monkeypatch.setattr(config, "ENV", "production")
    with pytest.raises(ValueError):
        get_authenticator()
    monkeypatch.setattr(config, "ENV", "development")
    assert isinstance(get_authenticator(), DevAuthenticator)


def test_jwt_secret_falls_back_to_dev_key_in_development(monkeypatch):
    monkeypatch.setattr(config, "AUTH_PROVIDER", "jwt")
    monkeypatch.setattr(config, "AUTH_CHECK_SESSION", False)
    monkeypatch.setattr(config, "AUTH_JWT_SECRET", "")
    monkeypatch.setattr(config, "ENV", "development")
    auth = get_authenticator()
    assert auth.authenticate(make_jwt(secret=config.DEV_JWT_SECRET)) == "usr_123"


@pytest.mark.parametrize("secret", ["", "too-short", "development-only-session-signing-key-change-me"])
def test_production_refuses_missing_short_or_published_secrets(monkeypatch, secret):
    monkeypatch.setattr(config, "AUTH_PROVIDER", "jwt")
    monkeypatch.setattr(config, "AUTH_JWT_SECRET", secret)
    monkeypatch.setattr(config, "ENV", "production")
    with pytest.raises(ValueError):
        get_authenticator()


# --- jwt + apps/api session check ----------------------------------------------------

def me_handler(seen, status=200, user_id="usr_123", permissions=("ai:invoke",)):
    def handler(request):
        seen.append(request)
        if status != 200:
            return httpx.Response(status)
        return httpx.Response(200, json={"user": {"id": user_id}, "permissions": list(permissions)})
    return handler


def checked_jwt(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    check = ApiAuthenticator("http://api.test", client=client, required_permission="ai:invoke")
    return JwtAuthenticator(SECRET, session_check=check)


def test_session_check_accepts_a_live_session():
    seen = []
    token = make_jwt()
    assert checked_jwt(me_handler(seen)).authenticate(token) == "usr_123"
    assert seen[0].headers["cookie"] == f"qi_session={token}"


def test_session_check_rejects_a_revoked_session():
    with pytest.raises(AuthError) as e:
        checked_jwt(me_handler([], status=401)).authenticate(make_jwt())
    assert e.value.status_code == 401


def test_session_check_requires_the_permission():
    with pytest.raises(AuthError) as e:
        checked_jwt(me_handler([], permissions=["org:read"])).authenticate(make_jwt())
    assert e.value.status_code == 403


def test_session_check_rejects_a_token_for_someone_else():
    with pytest.raises(AuthError) as e:
        checked_jwt(me_handler([], user_id="usr_other")).authenticate(make_jwt())
    assert e.value.status_code == 401


def test_forged_token_never_reaches_the_api():
    def handler(_):
        raise AssertionError("a forged token should be rejected before asking apps/api")

    with pytest.raises(AuthError):
        checked_jwt(handler).authenticate(make_jwt(secret="x" * 40))


def test_session_check_api_down_is_503():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(AuthError) as e:
        checked_jwt(handler).authenticate(make_jwt())
    assert e.value.status_code == 503
