# apps/decision-cortex

Chat, roadmap generator, simulator, and MCP connectors (Group 2). The chat
backend and the MCP connector server are in place; the roadmap generator and
simulator are still to come.

- **Stack:** Python (chosen for the LLM/MCP tooling ecosystem), FastAPI —
  see `pyproject.toml` / `requirements.txt`. This is the one app in the
  monorepo that is *not* an npm workspace member.
- **Deploys** to Render via `.github/workflows/deploy-staging.yml` /
  `deploy-production.yml` (staging auto-deploys on merge to `main`,
  production is manual-dispatch/tag-only — **no reviewer gate currently enforced**, see root README).
  The Render service must set `CHAT_DATABASE_URL`, `CHAT_AUTH_JWT_SECRET` (same value as apps/api's `SESSION_JWT_SECRET`; the service refuses to start without it), `CHAT_AUTH_API_URL` (apps/api's URL, for the per-request session check) and the `CHAT_LLM_*` vars below; the server listens on `$PORT`.
- **CI:** linted with `ruff`, typechecked with `mypy`, tested with `pytest`
  (see the `decision-cortex` job in `.github/workflows/ci.yml`).
- **Owner:** `@Sundeep-PV` (see `.github/CODEOWNERS`).

```bash
pip install -r requirements.txt
python -m src.main        # chat backend over HTTP on $PORT (default 8000); see Chat backend
python -m src.main mcp    # MCP connector server over stdio; see MCP connector server
python -m pytest          # runs the unit tests (no network needed; Postgres tests opt-in)
```

> `mcp` is pinned below 2.0 because mcp 2.x renamed `FastMCP` to `MCPServer`.

## MCP connector server

Pulls enterprise-architecture data from **BlueDolphin** and **LeanIX**, maps both
into one shared node/edge shape (the qros topology schema Peter's roadmap
generator expects), and exposes it through MCP tools.

Each source is wrapped with a timeout, retries and a circuit breaker, so one going
down never blocks the other's data. With no credentials set, each source falls
back to built-in sample data, so the server works offline for demos.

## Folder layout

```
apps/decision-cortex/
├── src/
│   ├── main.py               entry point: python -m src.main [chat|mcp]
│   ├── chat/                 the chat backend (see Chat backend below)
│   └── connectors/           the MCP connector code
│       ├── config.py             switches: INCLUDE_CRYPTO_FIELDS, CACHE_SECONDS
│       ├── schema.py             Node, Edge, HealthStatus, standard field lists
│       ├── normalize.py          raw source fields -> standard attributes; edge rules
│       ├── resilience.py         CircuitBreaker + call_resilient (timeout/retry)
│       ├── sources/
│       │   ├── bluedolphin.py    BlueDolphin REST client + parser
│       │   ├── leanix.py         LeanIX GraphQL client + parser
│       │   └── samples.py        offline sample data for both sources
│       ├── topology.py           pulls both sources in parallel and merges them
│       ├── applications.py       builds Peter's Application records
│       ├── export.py             CSV tables + writer
│       └── tools.py              the MCP tools
├── tests/                    one test file per module (conftest.py resets state)
└── example_output/           what export_csv writes using the sample data
```
How data flows through it:

```
sources/bluedolphin.py ─┐                        ┌─> applications.py ─┐
                        ├─> topology.py (merge) ─┤                    ├─> tools.py (MCP)
sources/leanix.py ──────┘                        └─> export.py ───────┘
        (both use normalize.py + resilience.py)
```

## MCP tools

| Tool | What it returns |
|---|---|
| `fetch_applications()` | Applications in Peter's schema (see below) |
| `fetch_nodes(node_type=None)` | Nodes from both sources, optionally one type |
| `fetch_edges(edge_type=None)` | Edges from both sources, optionally one type |
| `health_check()` | Whether each source is answering |
| `export_csv(output_dir="export")` | Writes one CSV per entity type |

Every tool except `health_check` also returns `sources_ok`, `sources_failed`,
`is_partial` and `mode` (`sample` or `live` per source), so a caller can tell when
one source's data is missing.

## What gets pulled

**Nodes**

| Type | Main fields |
|---|---|
| `application` | owner, status, lifecycle, end of life, business criticality, hosting, vendor |
| `data_object` | data classification / sensitivity, owner, retention |
| `interface` | data flows between applications, protocols |
| `it_component` | tech stack under apps (OS, databases, middleware, platforms), lifecycle, end of life, vendor |
| `business_capability` | what the business does, for exec-level grouping |
| `provider` | vendors / suppliers |

**Edges**

| Type | Meaning |
|---|---|
| `depends_on` | app → app it needs (drives migration order) |
| `uses_data` | app → data object |
| `runs_on` | app → IT component |
| `supports` | app → business capability |
| `provides_interface` / `consumes_interface` / `connects_interface` | app → interface |
| `carries_data` | interface → data object |
| `supplied_by` | app or IT component → provider |

Source fields that don't match a standard attribute land in `other_properties`.

## Application output (Peter's schema)

`fetch_applications` and `applications.csv` use the roadmap generator's Application
fields, in this order:

```
id, name, description, business_unit, owner, business_criticality,
data_sensitivity, data_longevity, vendor_dependency, tech_stack,
deployment_environment, migration_complexity, cryptography,
pqc_readiness, network_protocols, network_exposure, crypto_agility,
key_management_type
```

When an app doesn't record a field itself, the field is filled from what the app is connected to:

| Field | Derived from |
|---|---|
| `data_sensitivity` | most sensitive data object the app uses |
| `data_longevity` | retention of the data objects the app uses |
| `vendor_dependency` | app vendor + its providers + vendors of its tech stack |
| `tech_stack` | IT components the app runs on |
| `network_protocols` | app's own protocols + those of its interfaces |

`migration_complexity` isn't a standard field in either tool, so it's only filled
if the customer has a custom field for it. `applications.csv` adds extra context
columns after Peter's fields (source, lifecycle, depends_on, needed_by, …).

### Crypto fields are off for now

Encryption and crypto fields (algorithms, key lengths, certificates, PQC readiness)
are dropped on purpose until the team decides how to handle them. Peter's schema
keeps those columns, but they stay empty. To include them, set
`INCLUDE_CRYPTO_FIELDS = True` in `src/connectors/config.py`.

## CSV export

`export_csv` writes these files. `example_output/` shows them built from the
sample data.

| File | Contents |
|---|---|
| `applications.csv` | Peter's schema + context columns |
| `dependencies.csv` | every `depends_on` edge |
| `data_objects.csv` | data objects, which apps use them, which interfaces carry them |
| `interfaces.csv` | interfaces, provider/consumer apps, data carried |
| `it_components.csv` | tech stack, lifecycle, end of life, which apps run on it |
| `business_capabilities.csv` | capabilities and the apps supporting them |
| `relationships.csv` | every edge of every type |

## Connecting real data

Set environment variables before starting the server. You don't need to change
any code. Each source switches from sample data to live data on its own, as soon
as its variables are set.

**BlueDolphin**

| Variable | Value |
|---|---|
| `BLUEDOLPHIN_API_KEY` | your user API key (BlueDolphin → user settings) |
| `BLUEDOLPHIN_TENANT` | your tenant name |
| `BLUEDOLPHIN_REGION` | `eu` (default) or `us` |

**LeanIX**

| Variable | Value |
|---|---|
| `LEANIX_API_TOKEN` | API token (LeanIX admin → technical users) |
| `LEANIX_HOST` | your LeanIX host, e.g. `acme.leanix.net` |

### Things to check on the first live run

- **BlueDolphin object type names differ per tenant.** If a type comes back
  empty, add the tenant's name for it to `TYPE_MAP` in
  `src/connectors/sources/bluedolphin.py`.
- **Custom property names differ per tenant too** (e.g. "Business Criticality"
  vs "Criticality"). Add missing names to `FIELD_ALIASES` in
  `src/connectors/normalize.py`. Anything not matched still lands in
  `other_properties`.
- **BlueDolphin's `related_objects` layout isn't documented publicly.**
  `_relation_parts()` in `bluedolphin.py` handles the likely shapes. If
  `dependencies.csv` is empty but BlueDolphin shows relationships, that function
  needs adjusting.
- **LeanIX field names can vary with the workspace's meta model.** A GraphQL
  error naming a field means that field needs removing or renaming in
  `TYPE_FIELDS` in `src/connectors/sources/leanix.py`.

## Tests

```sh
python -m pytest -v
```

The tests need no credentials or network access. The "live" tests point the real
HTTP code at fake BlueDolphin and LeanIX APIs (`httpx.MockTransport`), so they check
the request and parsing logic without calling the real services.

## Chat backend

Per-user chat sessions, conversation storage (PostgreSQL), and context-window handling with running summaries. The LLM layer is provider-agnostic; by default `echo` stands in for a real model. There are no accounts or login page here: sign-in belongs to `apps/api` (see [Auth](#auth)), and the UI belongs to `apps/web`.

### Run

```
docker compose up -d --wait          # Postgres 16 on localhost:5432 (user/pass/db: chat)
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
rem Local development only: without this the service runs as production and refuses
rem to start without a real JWT secret. In development both apps default to the same
rem dev signing key; set CHAT_AUTH_JWT_SECRET if apps/api uses another one.
set CHAT_ENV=development
.venv\Scripts\python -m src.main     # or: uvicorn src.chat.app:app --reload
```

Check http://127.0.0.1:8000/health (or `$PORT`). Chat requests also need apps/api running (each one is checked with its `GET /v1/me`). To poke the API without signing in through apps/web, run with `CHAT_AUTH_PROVIDER=dev` (development only), where any bearer token works and is used as the user id:

```
curl -X POST localhost:8000/api/sessions -H "Authorization: Bearer usr_dev" -H "Content-Type: application/json" -d "{}"
```

The schema is created (and upgraded) automatically on startup. To skip Postgres for a quick local run, set `CHAT_DATABASE_URL=sqlite:///chat.db`.

Tests run against SQLite by default. To also run them against Postgres, point them at a separate database (the tests wipe it):

```
docker compose exec postgres psql -U chat -d chat -c "CREATE DATABASE chat_test"
set CHAT_TEST_DATABASE_URL=postgresql://chat:chat@127.0.0.1:5432/chat_test
.venv\Scripts\pytest
```

### Layout

All chat code lives in `src/chat/`, with its tests in `tests/chat/`.

| File | Purpose |
|---|---|
| `src/chat/storage/` | Storage backends behind one `Store` interface: `postgres.py` (default), `sqlite.py` (fallback) |
| `src/chat/auth.py` | Turns the request's bearer JWT into a user id: verifies apps/api's session JWT (or asks `apps/api`, or the `dev` stand-in) |
| `src/chat/sessions.py` | Lifecycle (create / close / reopen / expire / delete), ownership checks, the chat turn, and summarizing trimmed history |
| `src/chat/context.py` | Fits history into a token budget (system prompt plus the newest messages) |
| `src/chat/llm/` | Provider-agnostic LLM layer: `base.py` interface and tool loop, one adapter per API style, registry in `__init__.py` |
| `src/chat/tools.py` | The MCP connector tools the assistant may call (see [Assistant tools](#assistant-tools-mcp-connectors)) |
| `src/chat/app.py` | REST API |
| `src/main.py` | Service entry point: `python -m src.main` runs the chat app, `python -m src.main mcp` the MCP connector server |

### Auth

Auth is JWT. The chat backend keeps no accounts: `apps/api` signs the user in and issues the session as an HS256 JWT in the HttpOnly `qi_session` cookie (claims `sub` = user id, `sid`, `jti`, `iat`, `exp`; see `apps/api/src/shared/utils/jwt.ts`). The browser never sees it. The `apps/web` server proxy (`apps/web/app/api/chat/[...path]/route.ts`) reads the cookie and forwards it:

```
Browser --cookie--> apps/web /api/chat/* --GET /v1/me (cookie)--> apps/api        live session? ai:invoke?
                                         --Authorization: Bearer <jwt>--> decision-cortex   verifies JWT, user = sub
```

Both hops check the session. The web proxy asks `apps/api` before forwarding, and the chat backend checks again on its own, so calling decision-cortex directly gets no further than going through apps/web: the JWT's signature and expiry are verified locally (a forged token never costs an API call), then `GET /v1/me` with the token as the session cookie confirms the session hasn't been revoked (sign-out, password reset, idle timeout) and that the user has `ai:invoke` in their active organization. Chats are stored under `sub`. `CHAT_AUTH_PROVIDER` picks how:

| `CHAT_AUTH_PROVIDER` | Behaviour |
|---|---|
| `jwt` (default) | Verifies the HS256 signature with `CHAT_AUTH_JWT_SECRET` (falls back to `SESSION_JWT_SECRET`), which **must equal apps/api's `SESSION_JWT_SECRET`**. Header must be exactly `{"alg":"HS256","typ":"JWT"}`, signature compared in constant time, `sub`/`sid`/`jti` required, `exp` enforced; any failure → 401. Then the session check: revoked → 401, missing `CHAT_AUTH_REQUIRED_PERMISSION` → 403, apps/api unreachable → 503. `CHAT_AUTH_CHECK_SESSION=false` skips the check (not recommended: revoked tokens then work here until they expire, up to 12 h) |
| `api` | Only the `GET /v1/me` session and permission check, no local signature check |
| `dev` | No check: the token is used as the user id. Refused unless `CHAT_ENV=development` or `test` |

**Fails closed.** `CHAT_ENV` defaults to `production`. Outside `development`/`test` the service refuses to start without a JWT secret, with one shorter than 32 characters, with apps/api's published development key, or with `dev` auth. In development a missing secret falls back to apps/api's development key, with a warning.

### Assistant tools (MCP connectors)

The assistant can call the [MCP connector server](#mcp-connector-server)'s tools while answering, so "which applications do we have?" or "what depends on the Payments Gateway?" is answered from BlueDolphin and LeanIX data rather than guessed. That is a side use: the MCP server's main job (feeding the roadmap generator and other MCP clients) is unchanged, and it still runs on its own with `python -m src.main mcp`.

- `src/chat/tools.py` calls the MCP server in-process (`FastMCP.list_tools` / `call_tool`): the same tool list, descriptions, input schemas and validation an MCP client sees over stdio, without running a second process. The connectors get one long-lived event loop, so their caches and circuit breakers work as they do in the MCP server.
- Read-only tools only by default: `fetch_nodes`, `fetch_applications`, `fetch_edges`, `health_check`. `export_csv` writes files on the server, so it isn't offered.
- Needs a provider with tool use (`anthropic`, `openai`). With `echo` or a custom provider without `supports_tools`, chat works as before and no tools are offered.
- The model can make up to `CHAT_TOOL_MAX_ROUNDS` rounds of calls per reply. A tool failure, timeout or bad argument goes back to the model as an error result instead of failing the turn. Results are cut to `CHAT_TOOL_RESULT_MAX_CHARS`, so set `CHAT_CONTEXT_MAX_TOKENS` to the model's real window.
- Only the conversation is stored. The tool transcript isn't, but `POST /api/sessions/{id}/messages` returns `tools_used`, and the web UI shows a "[data] Looked up …" line under that reply.
- The connector data is not scoped per organization: every user with `ai:invoke` sees whatever BlueDolphin/LeanIX workspace the server is configured for. That's fine for one customer per deployment; multi-tenant use needs per-org connector credentials first.

### Context window

Each request carries the system prompt plus the newest messages that fit `CHAT_CONTEXT_MAX_TOKENS` (minus the reply reserve). Messages that no longer fit are folded by the model into a running summary that's stored on the session and appended to the system prompt, so long chats keep their earlier facts and decisions. The full history is always kept in the database. If the summary call fails the reply still goes ahead, just without the newest summary.

### Config (env vars)

`CHAT_DATABASE_URL` (default `postgresql://chat:chat@127.0.0.1:5432/chat`), `CHAT_SESSION_TTL_SECONDS` (default 24h idle, then expired), `CHAT_CONTEXT_MAX_TOKENS`, `CHAT_CONTEXT_RESERVED_FOR_REPLY` (also used as the reply's `max_tokens`), `CHAT_SUMMARY_MAX_TOKENS` (default 512), `CHAT_ENV` (default `production`; `development` or `test` for local work, see [Auth](#auth)), `CHAT_AUTH_PROVIDER` (`jwt`, `api` or `dev`), `CHAT_AUTH_JWT_SECRET` (or `SESSION_JWT_SECRET`), `CHAT_AUTH_CHECK_SESSION` (default `true`), `CHAT_AUTH_REQUIRED_PERMISSION` (default `ai:invoke`; empty disables), `CHAT_AUTH_SESSION_COOKIE` (default `qi_session`), `CHAT_AUTH_API_URL` (default `http://127.0.0.1:3001`, apps/api's local port), `CHAT_AUTH_TIMEOUT_SECONDS` (default 5), `CHAT_SESSION_LOCK_SECONDS` (how long a reply lock can be held; default 4× the LLM timeout + 30s), `CHAT_SYSTEM_PROMPT` (defaults to the QuantumReady assistant prompt in `src/chat/config.py`), `CHAT_TOOLS` (`mcp` default, or `none`), `CHAT_MCP_TOOLS` (comma-separated allowlist; default the four read-only tools), `CHAT_TOOL_MAX_ROUNDS` (default 5), `CHAT_TOOL_RESULT_MAX_CHARS` (default 12000), `CHAT_TOOL_TIMEOUT_SECONDS` (default 30).

### Connecting an LLM

Set `CHAT_LLM_PROVIDER`, `CHAT_LLM_MODEL`, and, where needed, `CHAT_LLM_BASE_URL` / `CHAT_LLM_API_KEY` (plus `CHAT_LLM_TIMEOUT_SECONDS`).

| `CHAT_LLM_PROVIDER` | Works with |
|---|---|
| `echo` (default) | Nothing; echoes input for testing |
| `openai` | Any OpenAI-compatible `/chat/completions` API: OpenAI, Azure OpenAI, Ollama, vLLM, LM Studio, llama.cpp, Groq, Together, Mistral, DeepSeek, OpenRouter, Gemini (OpenAI-compatible endpoint) |
| `anthropic` | Anthropic Messages API |
| `my.module:MyClass` | Your own adapter, loaded by import path |

Examples:

```
# Local Ollama
set CHAT_LLM_PROVIDER=openai
set CHAT_LLM_BASE_URL=http://localhost:11434/v1
set CHAT_LLM_MODEL=llama3.1

# Gemini
set CHAT_LLM_PROVIDER=openai
set CHAT_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
set CHAT_LLM_MODEL=<gemini model id>
set CHAT_LLM_API_KEY=...
```

### Adding a provider

Subclass `LLMProvider` (`src/chat/llm/base.py`) and implement `complete(messages, max_tokens) -> str`. For tool use, also set `supports_tools = True` and implement `complete_turn(messages, max_tokens, tools) -> Turn`; the base class runs the tool loop. `messages` is always the neutral `[{"role": "system"|"user"|"assistant", "content": ...}]` list, system first; the adapter converts it to its API's format. Optionally override `count_tokens` with the model's real tokenizer so context trimming is accurate. Then either add it to `PROVIDERS` in `src/chat/llm/__init__.py` or point `CHAT_LLM_PROVIDER` at it (`mypkg.bedrock:BedrockProvider`). The constructor receives `model`, `base_url`, `api_key` and `timeout` keyword args.

Also set `CHAT_CONTEXT_MAX_TOKENS` to the model's context window. A failed LLM call returns HTTP 502; the user's message stays saved.

Not done yet: streaming replies, accurate token counts (adapters use a ~4 chars/token estimate unless they override `count_tokens`), and caching the `/v1/me` session checks (apps/web and decision-cortex each make one per chat request).
