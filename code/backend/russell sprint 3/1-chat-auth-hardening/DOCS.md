# 1. Chat auth: JWT verification and hardening

**Commits:** `8bfe671` (JWT verification, part of the chat integration) and
`4810818` "Harden chat auth: fail closed and check sessions in the chat backend"
**Repo path:** `apps/decision-cortex/src/chat/`

## What it does

The chat backend has no accounts of its own. Control Tower's apps/api signs the
user in and issues the session as an HS256 JWT. decision-cortex trusts that
token, but checks it twice:

1. **Locally:** it verifies the JWT's signature and expiry with the shared
   secret. A forged or expired token never costs a network call.
2. **With apps/api:** it calls `GET /v1/me`, with the token as the
   `qi_session` cookie, to confirm the session hasn't been revoked (sign-out,
   password reset, idle timeout) and that the user has `ai:invoke` in their
   active organization.

Calling decision-cortex directly therefore gets no further than going through
apps/web. The web proxy (3-chat-frontend-integration) does the same check, so there are two independent
gates.

## Files (final versions, repo path `apps/decision-cortex/`)

| File | What it does |
|---|---|
| `src/chat/auth.py` | `JwtAuthenticator` (local verification + session check), `ApiAuthenticator` (`/v1/me` check), `DevAuthenticator` (development only), and `get_authenticator()`, which picks one and refuses unsafe configs |
| `src/chat/config.py` | All chat settings, including the auth, LLM and tool (2-mcp-integration) env vars |
| `tests/chat/test_auth.py` | Auth unit tests (below) |
| `tests/chat/test_chat.py` | API-level auth tests: sign-in required, accepts apps/api's JWT |
| `README.md` | decision-cortex's README, with the Auth, Assistant tools and Config sections written in this sprint |
| `patches/` | `4810818` exactly as made (`8bfe671` is in 3-chat-frontend-integration's patches) |

## JWT verification rules (`JwtAuthenticator`)

The rules match the issuer (`apps/api/src/shared/utils/jwt.ts`):

- **Fixed algorithm.** The header must be exactly
  `{"alg":"HS256","typ":"JWT"}`. The algorithm is never read from the token,
  so `alg: none` and HS512 tricks are rejected.
- **Constant-time comparison** of the signature.
- **Required claims:** `sub`, `sid` and `jti` must be non-empty strings, and
  `exp` must be a number in the future.
- **One answer for every failure:** 401, with no hint about which check
  failed.
- The user id is `sub`, and it must match what apps/api's `/v1/me` returns.

## Fail closed (`4810818`)

- **`CHAT_ENV` defaults to `production`.** Outside `development`/`test`, the
  service **refuses to start** with:
  - no JWT secret;
  - a secret shorter than 32 characters;
  - apps/api's published development key;
  - `CHAT_AUTH_PROVIDER=dev`.
- **Auth is configured before the DB pool starts**, so a refused config exits
  immediately instead of hanging.
- **In development**, a missing secret falls back to apps/api's dev key, with
  a warning.
- **Local URLs use `127.0.0.1`, not `localhost`.** On Windows, `localhost` can
  add seconds to every connection.

## Status codes

| Situation | Response |
|---|---|
| No, malformed, forged or expired token | 401 (no apps/api call made) |
| Valid signature, but session revoked | 401 |
| User lacks `ai:invoke` | 403 |
| apps/api unreachable or broken | 503 (try again), never 401 |

## Config (env vars)

| Variable | Default | Meaning |
|---|---|---|
| `CHAT_ENV` | `production` | `development` / `test` enable the dev shortcuts |
| `CHAT_AUTH_PROVIDER` | `jwt` | `jwt` (local + session check), `api` (session check only), `dev` (token = user id; dev only) |
| `CHAT_AUTH_JWT_SECRET` | falls back to `SESSION_JWT_SECRET` | **Must equal apps/api's `SESSION_JWT_SECRET`** |
| `CHAT_AUTH_CHECK_SESSION` | `true` | `false` skips the `/v1/me` check (not recommended: revoked tokens then work for up to 12 h) |
| `CHAT_AUTH_REQUIRED_PERMISSION` | `ai:invoke` | Empty disables the permission check |
| `CHAT_AUTH_API_URL` | `http://127.0.0.1:3001` | apps/api's URL |
| `CHAT_AUTH_SESSION_COOKIE` | `qi_session` | The cookie name apps/api reads |
| `CHAT_AUTH_TIMEOUT_SECONDS` | 5 | Timeout for the `/v1/me` call |

**Deploy note:** the Render service must set `CHAT_AUTH_JWT_SECRET` (the same
value as apps/api's `SESSION_JWT_SECRET`) and `CHAT_AUTH_API_URL`, or it won't
start.

## Tests (`tests/chat/test_auth.py`)

- **Accepts:** valid tokens, including one actually produced by apps/api's
  `signSessionJwt`, so the two sides are proven compatible.
- **Rejects with 401:**
  - missing or malformed tokens;
  - a forged signature;
  - an expired token;
  - a missing `sub`, `sid` or `jti`;
  - `alg: none` or HS512;
  - a truncated signature;
  - an unsigned token.
- **Session check:**
  - apps/api says 401 or 403: 401;
  - the user lacks `ai:invoke`: 403;
  - apps/api is down or returns a bad shape: 503;
  - a forged token never triggers an API call.
- **Config:** provider selection; production is the default; `dev` auth is
  refused in production; the dev key is used only in development; production
  refuses a missing, short or published secret.

Also covered in 4-e2e-testing: `test_chat_process.py` (the same refusals
verified by actually starting the process) and the cross-service suite (sign-out, forgery and permission checks against the
real apps/api).
