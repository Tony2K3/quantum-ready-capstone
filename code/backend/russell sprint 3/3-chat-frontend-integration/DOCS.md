# 3. Chat frontend integration: connecting the chat backend to the Control Tower UI

**Commits:** `8bfe671` "Connect the chat backend to the client UI with JWT auth",
`42c6437` "Show users their past chats in the assistant"
**Branch:** `feature/mcp-frontend-integration` (chatbackend merged into client-ui-changes)

## What it does

Before this, the chat backend (decision-cortex) and the Control Tower web app
were separate: the Assessment page's assistant was a mockup. This work makes
the assistant live and signs users in through Control Tower's own auth. There
is no second login and no token handling in the browser.

```
Browser --qi_session cookie--> apps/web /api/chat/*  --GET /v1/me (cookie)-->  apps/api
                                       |                 session live? ai:invoke?
                                       |  Authorization: Bearer <same JWT>
                                       v
                                 decision-cortex  (verifies the JWT, stores chats under its `sub`)
```

## Files (final versions, as of `4810818`)

| File (repo path under `apps/`) | What it does |
|---|---|
| `web/app/api/chat/[...path]/route.ts` | **The proxy.** Server-side, it reads the HttpOnly `qi_session` cookie, asks apps/api `GET /v1/me` whether the session is live and has `ai:invoke`, then forwards to decision-cortex with `Authorization: Bearer <jwt>` |
| `web/lib/chat.ts` | Browser client: `listChats`, `createChat`, `getChat`, `reopenChat`, `sendChatMessage`, plus types (`ChatSession`, `ChatMessage`, `ChatTurn` with `tools_used`) |
| `web/components/app/AssessmentAssistant.tsx` | The live assistant UI: chat history, suggested questions, sending, reopening expired chats, and the "Looked up ... from BlueDolphin and LeanIX" line |
| `web/app/dashboard/assessment/page.tsx` | Shows the assistant only to roles with `ai:invoke` |
| `patches/` | The two commits exactly as made, applicable with `git am` |

The decision-cortex half of `8bfe671` (JWT verification in `auth.py` and
`config.py`) is in **1-chat-auth-hardening**, because `4810818` reworked the same files and
its versions are final. `8bfe671` also made one-line edits to
`web/mock/roles.ts` and `web/mock/types.ts`, the README files and
`DEVELOPER_GUIDE.md`. Those edits are in the patch.

## The proxy (`route.ts`) in detail

- **Only `sessions` routes are forwarded.** `/api/chat/sessions/abc/messages`
  becomes `${CHAT_API_BASE_URL}/api/sessions/abc/messages`. Anything else, or
  `.`, `..` or empty path segments, returns 404.
- **CSRF:** unsafe methods with a foreign `Origin` get 403 `csrf_failed`.
- **Session check first:**

  | apps/api answer | Proxy returns |
  |---|---|
  | 401 | 401 `unauthenticated` ("Please sign in again") |
  | No `ai:invoke` | 403 `forbidden` |
  | Down | 502 `store_unavailable` |
  | Timed out | 504 `store_unavailable` |

  An outage is never reported as "sign in again".
- **Error envelope:** decision-cortex's `{detail}` errors are reshaped into
  apps/api's `{error:{code,message}}` (`not_found`, `conflict`,
  `invalid_request`, `assistant_unavailable`), so `lib/api.ts` handles both
  the same way. 5xx messages are generic, so backend details don't leak.
- **Timeouts:** the API check uses `API_TIMEOUT_MS` (8 s). The chat call uses
  `CHAT_API_TIMEOUT_MS` (120 s), because a reply waits on the LLM.

**Env vars (apps/web):** `API_BASE_URL`, `CHAT_API_BASE_URL` (default
`http://127.0.0.1:8000`), `API_TIMEOUT_MS`, `CHAT_API_TIMEOUT_MS`,
`NEXT_PUBLIC_WEB_ORIGIN`.

## The assistant UI (`AssessmentAssistant.tsx`)

- **Past chats (`42c6437`).** Chats expire after 24 h idle, so originally a
  returning user saw an empty chat. Now the assistant:
  - lists **every** chat (active, closed or expired);
  - opens the most recent on load, whatever its status;
  - opens any chat on click.
- **Sending** reopens the chat first if it expired or was closed elsewhere,
  then retries once.
- **Suggested questions** start a conversation in one click.
- **Data lookups (added in 2-mcp-integration):** under a reply that used connector
  data, the UI shows e.g. "[data] Looked up applications, dependencies from
  BlueDolphin and LeanIX", built from the turn's `tools_used`.

## Tested by

- `tests/chat/test_auth.py` and `tests/chat/test_chat.py` (decision-cortex
  side).
- The end-to-end suite in **4-e2e-testing**: every proxy behaviour above (session
  check, 401/403, CSRF, route guard, error envelope, outages) is tested against
  the real apps/api and decision-cortex.
