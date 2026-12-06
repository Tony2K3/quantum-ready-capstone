"""Who is making the request.

The chat backend has no accounts of its own; sign-in belongs to apps/api.
apps/api issues the session as an HS256 JWT in the `qi_session` cookie. The
apps/web server reads that cookie and forwards it here as
`Authorization: Bearer <jwt>`, and an Authenticator turns it into a user id.
CHAT_AUTH_PROVIDER picks one:

  - "jwt" (default): verify the token locally with the secret apps/api signs
    it with (CHAT_AUTH_JWT_SECRET, or SESSION_JWT_SECRET). Forged and expired
    tokens are rejected here without a network call. Then, unless
    CHAT_AUTH_CHECK_SESSION=false, apps/api's GET /v1/me confirms the session
    is still live and has CHAT_AUTH_REQUIRED_PERMISSION (ai:invoke). The user
    id is the `sub` claim, which must match the API's answer.
  - "api": only ask apps/api's GET /v1/me (same session and permission check).
  - "dev": the token *is* the user id, unchecked. Refused unless
    CHAT_ENV=development or test.

Outside development the service fails closed: it will not start without a
real secret of at least 32 characters, and never with apps/api's published
development key.
"""
import base64
import binascii
import hashlib
import hmac
import json
import logging
import time

import httpx

from . import config
from .sessions import SessionError

log = logging.getLogger(__name__)


class AuthError(SessionError):
    def __init__(self, message: str = "Not signed in", status_code: int = 401):
        super().__init__(message, status_code)


NO_PERMISSION = "Your role does not include the assistant in this organization"


class Authenticator:
    def authenticate(self, token: str | None) -> str:
        """The user id for this token; raises AuthError if there isn't one."""
        raise NotImplementedError


def _b64url_decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


class JwtAuthenticator(Authenticator):
    """Verifies apps/api's session JWT (see apps/api/src/shared/utils/jwt.ts).

    Same rules as the issuer: the algorithm is fixed at HS256 and never read
    from the token to decide how to verify it, the signature is compared in
    constant time, and every failure is the same 401.
    """

    def __init__(self, secret: str, leeway_seconds: int = 0, session_check: "ApiAuthenticator | None" = None):
        if not secret:
            raise ValueError("JwtAuthenticator needs a secret")
        self.secret = secret.encode()
        self.leeway = leeway_seconds
        self.session_check = session_check

    def authenticate(self, token: str | None) -> str:
        claims = self.verify(token) if token else None
        if claims is None:
            raise AuthError()
        if self.session_check is not None:
            assert token is not None
            # Signature first, so a forged token never costs an API call.
            if self.session_check.authenticate(token) != claims["sub"]:
                raise AuthError()
        return claims["sub"]

    def verify(self, token: str) -> dict | None:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        encoded_header, encoded_payload, signature = parts
        try:
            header = json.loads(_b64url_decode(encoded_header))
        except (ValueError, binascii.Error):
            return None
        if not isinstance(header, dict) or header.get("alg") != "HS256" or header.get("typ") != "JWT":
            return None

        expected = hmac.new(self.secret, f"{encoded_header}.{encoded_payload}".encode(), hashlib.sha256).digest()
        want = base64.urlsafe_b64encode(expected).rstrip(b"=")
        if not hmac.compare_digest(signature.encode(), want):
            return None

        try:
            claims = json.loads(_b64url_decode(encoded_payload))
        except (ValueError, binascii.Error):
            return None
        if not isinstance(claims, dict):
            return None
        if not all(isinstance(claims.get(k), str) and claims[k] for k in ("sub", "sid", "jti")):
            return None
        exp = claims.get("exp")
        if not isinstance(exp, int | float) or isinstance(exp, bool) or exp + self.leeway <= time.time():
            return None
        return claims


class ApiAuthenticator(Authenticator):
    """Asks apps/api's GET /v1/me who the token belongs to."""

    def __init__(
        self,
        base_url: str,
        timeout: float = 5,
        client: httpx.Client | None = None,
        cookie_name: str = "qi_session",
        required_permission: str = "",
    ):
        self.url = base_url.rstrip("/") + "/v1/me"
        self.cookie_name = cookie_name
        self.required_permission = required_permission
        self.client = client or httpx.Client(timeout=timeout)

    def authenticate(self, token: str | None) -> str:
        if not token:
            raise AuthError()
        try:
            # apps/api reads the session from its cookie; the bearer header is
            # sent as well in case it later accepts one.
            resp = self.client.get(
                self.url,
                headers={"Authorization": f"Bearer {token}", "Cookie": f"{self.cookie_name}={token}"},
            )
        except httpx.HTTPError as e:
            log.warning("Auth check against %s failed: %s", self.url, e)
            raise AuthError("Sign-in service unavailable", 503) from e

        if resp.status_code in (401, 403):
            raise AuthError()
        if resp.status_code != 200:
            log.warning("Auth check against %s returned HTTP %s", self.url, resp.status_code)
            raise AuthError("Sign-in service unavailable", 503)
        try:
            me = resp.json()
            user_id = me["user"]["id"]
        except (ValueError, KeyError, TypeError):
            me, user_id = {}, None
        if not isinstance(user_id, str) or not user_id:
            log.warning("Auth check against %s returned no user.id", self.url)
            raise AuthError("Sign-in service unavailable", 503)
        if self.required_permission:
            permissions = me.get("permissions") if isinstance(me, dict) else None
            if not isinstance(permissions, list) or self.required_permission not in permissions:
                raise AuthError(NO_PERMISSION, 403)
        return user_id


class DevAuthenticator(Authenticator):
    """Trusts the token as the user id. For local development and tests only."""

    def authenticate(self, token: str | None) -> str:
        if not token:
            raise AuthError()
        return token


def _jwt_secret() -> str:
    secret = config.AUTH_JWT_SECRET
    if config.is_dev():
        if not secret:
            log.warning("No CHAT_AUTH_JWT_SECRET set; using apps/api's development-only signing key")
            return config.DEV_JWT_SECRET
        return secret
    # Production: fail closed rather than accept tokens anyone could mint.
    if not secret:
        raise ValueError(
            "CHAT_AUTH_JWT_SECRET (or SESSION_JWT_SECRET) is required: set it to apps/api's "
            "SESSION_JWT_SECRET, or set CHAT_ENV=development for local development"
        )
    if secret == config.DEV_JWT_SECRET:
        raise ValueError("CHAT_AUTH_JWT_SECRET is apps/api's published development key; use a real secret")
    if len(secret) < 32:
        raise ValueError("CHAT_AUTH_JWT_SECRET must be at least 32 characters")
    return secret


def _api_authenticator() -> ApiAuthenticator:
    return ApiAuthenticator(
        config.AUTH_API_URL,
        config.AUTH_TIMEOUT_SECONDS,
        cookie_name=config.AUTH_SESSION_COOKIE,
        required_permission=config.AUTH_REQUIRED_PERMISSION,
    )


def get_authenticator() -> Authenticator:
    if config.AUTH_PROVIDER == "jwt":
        check = _api_authenticator() if config.AUTH_CHECK_SESSION else None
        if check is None:
            log.warning("CHAT_AUTH_CHECK_SESSION is off: revoked sessions and permissions are not checked here")
        return JwtAuthenticator(_jwt_secret(), session_check=check)
    if config.AUTH_PROVIDER == "api":
        return _api_authenticator()
    if config.AUTH_PROVIDER == "dev":
        if not config.is_dev():
            raise ValueError("CHAT_AUTH_PROVIDER=dev is refused outside CHAT_ENV=development or test")
        log.warning("CHAT_AUTH_PROVIDER=dev: requests are NOT authenticated; the bearer token is used as the user id")
        return DevAuthenticator()
    raise ValueError(f"Unknown CHAT_AUTH_PROVIDER {config.AUTH_PROVIDER!r}; choose 'jwt', 'api' or 'dev'")
