# End-to-end tests: AI features and Control Tower integration

These tests check the AI features (chat, MCP connectors, roadmap, simulator)
and the points where they meet Control Tower Core (auth and the API). Each
layer is tested in the place that can run it.

| Suite | Where | What it starts | Runs in |
|---|---|---|---|
| Cross-service chat | `e2e/ai-chat.e2e.test.ts` | real apps/api on Postgres, real decision-cortex process, apps/web chat proxy handler | `npm run test:e2e` (CI job `e2e`) |
| Chat backend as a process | `apps/decision-cortex/tests/e2e/test_chat_process.py` | `python -m src.main` with production JWT auth, a stand-in `/v1/me` | `pytest` |
| MCP connector server over stdio | `apps/decision-cortex/tests/e2e/test_mcp_stdio.py` | `python -m src.main mcp` and the MCP client SDK | `pytest` |
| Roadmap prioritization and plan data | `apps/web/test/roadmap.test.ts` | nothing (pure logic) | `npm test -w apps/web` |
| Simulator model and report | `apps/web/test/simulator-scenarios.test.ts` | nothing (pure logic) | `npm test -w apps/web` |

No suite needs an LLM API key or network access. The chat backend runs
`tests.e2e.scripted_llm:ScriptedToolProvider`, a deterministic model that
always calls a connector tool before answering. A reply like "You have 12
applications: …" could only have come from the connector data, so a passing
test shows the whole path ran.

## The cross-service path

```
qi_session cookie --> apps/web /api/chat/*  --GET /v1/me-->  apps/api (Postgres)
                          |  Bearer <jwt>
                          v
                     decision-cortex  --GET /v1/me-->  apps/api
                          |  tool loop
                          v
                     MCP connector tools (BlueDolphin / LeanIX sample data)
```

What `ai-chat.e2e.test.ts` checks:

- A member signs up, verifies, signs in and creates an org through apps/api.
  They chat through the web proxy, and the reply comes from `fetch_applications`
  or `fetch_edges`. The history is listed and stored.
- Every role in the matrix (readonly, enterprise_architect, cso, cto) can use
  the assistant, since `ai:invoke` is a baseline permission.
- Chats are private: another member of the same org gets 404 on read, send
  and delete.
- A user without `ai:invoke` (no organization) gets 403 at the proxy and also
  when calling decision-cortex directly.
- After sign-out, the still-validly-signed JWT gets 401 at both hops.
- Tokens apps/api never issued get 401: a forged signature, or the right
  secret with no session behind it.
- Proxy guards: no cookie gives 401, a foreign `Origin` gives 403
  `csrf_failed`, and non-`sessions` routes or path traversal give 404.
- Chat backend errors come back in apps/api's `{error: {code, message}}`
  envelope (404 `not_found`, 409 `conflict`).
- Outages: decision-cortex down gives 502 `assistant_unavailable`, and
  apps/api down gives 502 `store_unavailable`. Neither gives 401.

## Running locally

```bash
# 1. apps/api's database, migrated and seeded (same as apps/api's own tests)
npm run db:up      --workspace=apps/api
npm run db:migrate --workspace=apps/api
npm run db:seed    --workspace=apps/api

# 2. decision-cortex's Python deps (a venv at apps/decision-cortex/.venv is found automatically)
cd apps/decision-cortex && python -m venv .venv && .venv/Scripts/pip install -r requirements.txt && cd ../..

# 3. run
npm run test:e2e
```

`e2e/vitest.config.ts` loads `DATABASE_URL` the same way apps/api's own vitest
config does: from `apps/api/.env`, then from the Floci-generated
`apps/api/.env.floci`, which overrides it. Variables already set in the
environment, as in CI, win over `.env`. Without a database, or without a
Python that has the requirements installed, the suite skips and prints what is
missing. It never passes without checking anything. Set `E2E_PYTHON` to
choose the interpreter.

## On the AWS CI (Floci)

The AWS CI lives on `feature/upgrade-ci`. It runs the Floci emulator (RDS
PostgreSQL, ElastiCache, Cognito, Verified Permissions, S3, ...) in its
`tests` job instead of a plain Postgres service. This suite has been run
against it: merged onto that branch, then `npm run floci:up` and
`db:seed --workspace=apps/api`. All 12 tests passed on the emulated RDS
database, with the Cognito-era auth routes.

It works there because the suite builds apps/api through apps/api's own
`useApp()`, which on that branch wires the Cognito, policy and rate-limit
test doubles. The suite doesn't hand-build the app.

When that branch reaches main, delete this branch's standalone `e2e` job from
`ci.yml`. Then add these steps to the end of the `tests` job, which has already
started Floci, migrated and seeded by that point:

```yaml
      # The AI end-to-end suite reuses this job's emulator-backed database: real apps/api,
      # the real decision-cortex process and the apps/web chat proxy (see e2e/README.md).
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
          cache: 'pip'
          cache-dependency-path: apps/decision-cortex/requirements.txt

      - name: Install decision-cortex dependencies
        run: python -m pip install -r apps/decision-cortex/requirements.txt

      - name: Typecheck the AI end-to-end suite
        run: npm run typecheck:e2e

      - name: AI end-to-end tests (web proxy + api + decision-cortex)
        env:
          E2E_PYTHON: python
        run: npm run test:e2e
```

Merging also conflicts in `package.json` (keep both sides' scripts),
`apps/web/package.json` (take that branch's), `package-lock.json` (take that
branch's; it already has vitest) and `apps/decision-cortex/requirements.txt`
(take the chat backend's real list; that branch only has a placeholder).
`apps/web/vitest.config.ts` is identical on both branches, so it merges
cleanly.

Running Floci on Windows: if `floci:init` fails with `set: -: invalid option`
or `$'\r': command not found`, the shell scripts or `apps/api/.env` were
checked out with CRLF line endings. Convert them to LF. CI is unaffected
because it checks out on Linux.

## Not covered yet

- **Roadmap generator and simulator backends.** decision-cortex does not have
  them yet (see its README). The web app computes both from the Northwind
  sample. For now the tests pin the web logic and the data contract the
  generator will consume: `fetch_applications` must return Peter's
  Application schema, in order (`test_mcp_stdio.py`). Once the generator is
  built, add its flow to `ai-chat.e2e.test.ts`'s stack.
- **Browser-level UI.** The proxy route handler is called directly, not
  through `next dev` and a browser. Add Playwright when UI flows need
  covering.
- **Live BlueDolphin and LeanIX.** The connectors run on sample data. Their
  live HTTP code is covered by the `httpx.MockTransport` tests in
  `apps/decision-cortex/tests/`.
