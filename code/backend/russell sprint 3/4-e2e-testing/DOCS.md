# 4. End-to-end testing of AI features and Control Tower integration

**Ticket:** Full E2E testing of chat, roadmap generator, simulator and MCP
connectors, including the integration points with Control Tower Core (auth
and API). Parent milestone: M3, AI Feature Hardening & Launch.
**Owners:** Tony Cao & Russell Habib
**Branch:** `feature/e2e-ai-control-tower` (based on `feature/mcp-frontend-integration`; local, not pushed)
**Commits:** `a3525b8` (the tests), `701f068` (AWS/Floci CI alignment). Both are in `patches/`.

**56 new tests, all passing.** These test the work in folders 1-3.

| Subfolder | What it is | Tests |
|---|---|---|
| `cross-service/` | Real apps/api, the real decision-cortex process and the apps/web chat proxy, end to end | 12 |
| `decision-cortex/` | The MCP connector server over stdio, and the chat backend as a running process | 23 |
| `web-roadmap-simulator/` | Roadmap prioritization and plan data, simulator model and report | 21 |
| `ci-aws/` | The CI job, package changes, and how it all fits the AWS (Floci) CI | n/a |
| `patches/` | Both commits, ready for `git am` | n/a |

**Where the files go in the repo:**

| Here | Repo |
|---|---|
| `cross-service/*` | `e2e/` (`REPO_README.md` becomes `e2e/README.md`) |
| `decision-cortex/*` | `apps/decision-cortex/tests/e2e/` |
| `web-roadmap-simulator/*.test.ts` | `apps/web/test/` |
| `web-roadmap-simulator/vitest.config.ts` | `apps/web/vitest.config.ts` |
| `ci-aws/ci.yml` | `.github/workflows/ci.yml` |
| `ci-aws/package-changes.diff` | apply with `git apply` |

---

## A. Cross-service suite (`cross-service/`)

**Repo location:** `e2e/`
**Run:** `npm run test:e2e` (typecheck: `npm run typecheck:e2e`)
**Tests:** 12, all passing locally and against the AWS Floci emulator

### What it does

This suite starts the real stack the AI assistant runs on and sends requests
down the same path a browser would:

| Piece | How it runs in the test |
|---|---|
| **apps/api** (Control Tower Core) | In-process with apps/api's own test harness (`useApp()`), listening on a free port, on a real Postgres |
| **decision-cortex** (chat backend) | `python -m src.main` as a child process, in **production** auth mode: JWT verified with the shared secret, sessions checked against the apps/api above |
| **apps/web chat proxy** | The real `app/api/chat/[...path]/route.ts` handler, imported and called with real `NextRequest`s (no `next dev` needed) |

Users are created through apps/api's real flows: signup, email verification,
login and organization creation. That gives every test a genuine `qi_session`
cookie and JWT.

### Files

| File | Purpose |
|---|---|
| `ai-chat.e2e.test.ts` | The 12 tests |
| `support/stack.ts` | Starts and stops the stack: finds Python, boots apps/api, spawns decision-cortex, loads the web proxy |
| `vitest.config.ts` | Loads `apps/api/.env` then `.env.floci` (the same as apps/api's tests), and maps the `@/` alias to apps/web |
| `tsconfig.json` | Lets `tsc` typecheck the suite, including apps/api's Fastify types |
| `REPO_README.md` | The README that sits next to the suite in the repo (run instructions, Floci notes) |

### The 12 tests

| # | Test | What it proves |
|---|---|---|
| 1 | Answers a signed-in member from the MCP connectors | Full path works. The reply comes from `fetch_applications` / `fetch_edges`, and history is stored and listed |
| 2-5 | readonly / enterprise_architect / cso / cto can use the assistant | `ai:invoke` really is a baseline permission for every role |
| 6 | Chats are private within an organization | Another member gets 404 on read, send and delete, and the chat isn't in their list |
| 7 | User with no organization is refused | 403 at the web proxy **and** 403 when calling decision-cortex directly (defense in depth) |
| 8 | Signing out cuts access at both hops | The JWT is still validly signed, but both the proxy and decision-cortex return 401 because apps/api says the session is revoked |
| 9 | Tokens apps/api never issued are rejected | A forged signature gets 401. The right secret with no real session also gets 401 |
| 10 | Proxy guards | No cookie gives 401. A foreign `Origin` gives 403 `csrf_failed`. Unknown routes and `..` traversal give 404 |
| 11 | Error envelope | decision-cortex errors come back as apps/api's `{error:{code,message}}` (404 `not_found`, 409 `conflict`) |
| 12 | Outages | Chat backend down gives 502 `assistant_unavailable`. API down gives 502 `store_unavailable`. Never 401 ("sign in again") |

### Requirements

- **A database.** `DATABASE_URL` is read from the environment or from
  `apps/api/.env` / `.env.floci`, migrated and seeded:
  `npm run db:migrate -w apps/api && npm run db:seed -w apps/api`.
- **Python.** decision-cortex's requirements must be installed. The suite
  finds `apps/decision-cortex/.venv` automatically, or you can set
  `E2E_PYTHON`.

If either is missing, the suite **skips with a printed message**. It never
reports a pass without testing anything.

### Design notes

- **decision-cortex runs in production mode** (`CHAT_ENV=production`), so the
  tests exercise the fail-closed path rather than development shortcuts.
- **The web proxy is reloaded per scenario** (`loadChatProxy`) because it
  reads its upstream URLs at import. That's how the outage test points it at
  a dead port.
- **apps/api is loaded lazily** with a top-level `await import(...)`.
  Importing it opens the database pool, which throws without `DATABASE_URL`,
  so lazy loading is what lets the suite skip cleanly.
- **The app is built with apps/api's own `useApp()`.** On the AWS branch it
  also wires the Cognito, policy and rate-limit test doubles. That's why the
  suite works unchanged on both branches.

---

## B. decision-cortex process tests (`decision-cortex/`)

**Repo location:** `apps/decision-cortex/tests/e2e/`
**Run:** `cd apps/decision-cortex && python -m pytest tests/e2e -v` (also runs as part of the plain `pytest` in CI)
**Tests:** 23, all passing. ruff is clean.

The existing unit tests in `tests/chat/` and `tests/` wire objects together
inside the test. These tests start the service **as a separate process**
instead. That also covers the entry point (`src/main.py`), env-var config,
startup checks, uvicorn and the MCP stdio transport. No credentials or network
are needed.

### Files

#### `scripted_llm.py`: the deterministic test model

A stand-in LLM provider (`ScriptedToolProvider`) that behaves like a model
that always looks things up first:

| Question contains | Tool it calls |
|---|---|
| "depend..." | `fetch_edges(edge_type="depends_on")` |
| "health" / "status" | `health_check()` |
| anything else | `fetch_applications()` |

Once the tool result comes back, it answers from that result, for example
"You have 12 applications: A, B, ...". Plug it in with:

```
CHAT_LLM_PROVIDER=tests.e2e.scripted_llm:ScriptedToolProvider
```

Both this folder's tests and the cross-service suite (the cross-service suite (A)) use it.

#### `test_mcp_stdio.py`: the MCP connector server over stdio (8 tests)

Starts `python -m src.main mcp` and talks to it with the official MCP client
SDK, the way any MCP client would.

| Test | Checks |
|---|---|
| Lists every connector tool | All 5 tools are registered, each with a description and an object input schema |
| `fetch_applications` matches the roadmap generator's schema | Every record has **Peter's Application fields, in order**. Crypto fields stay empty while `INCLUDE_CRYPTO_FIELDS` is off. Both sources are OK and in sample mode |
| Nodes and edges form a consistent graph | Every edge points at nodes that exist (no dangling dependencies to throw off migration order) |
| Unknown filters | Return empty results, not errors |
| `health_check` | Reports both BlueDolphin and LeanIX |
| Bad arguments | Give a tool error, not a crash, and the server keeps answering |
| `export_csv` | Writes all 7 CSVs, row counts match, and `applications.csv` starts with Peter's fields |
| `example_output/` | The checked-in example CSV headers still match the code |

#### `test_chat_process.py`: the chat backend as a running server (15 tests)

Starts `python -m src.main` on a free port with **production** JWT auth. A
small stand-in apps/api serves `GET /v1/me`, so sessions can be signed in,
revoked or given different permissions per test.

| Test | Checks |
|---|---|
| Production refuses unsafe auth (x4) | The process **exits at startup** with no secret, a short secret, apps/api's published dev key, or `dev` auth |
| `/health` needs no token | Health probe works unauthenticated |
| Missing, malformed, forged or expired tokens (x4) | 401, and **apps/api is never called** (rejected on signature alone) |
| Revoked session | A valid signature but a revoked session gives 401 |
| No `ai:invoke` | 403 |
| apps/api down | 503 (try again), not 401 |
| Chat answers from the connectors | Real tool loop: `tools_used == ["fetch_applications"]`, then `["fetch_edges"]`. History is stored |
| Users can't see each other's chats | 404 on read, send and delete for another user |
| Session lifecycle | Rename, close (send gives 409), reopen, send, delete (then 404) |

### Notes

- The subprocesses strip `CHAT_*`, `BLUEDOLPHIN_*` and `LEANIX_*` from the
  environment, so a developer's live credentials can't leak into a test run.
- Each chat server uses its own temporary SQLite database.

---

## C. Roadmap and simulator tests (`web-roadmap-simulator/`)

**Repo location:** `apps/web/test/` and `apps/web/vitest.config.ts`
**Run:** `npm test -w apps/web`
**Tests:** 21, all passing

The roadmap generator and simulator don't have backends yet. The web app
computes both from the Northwind sample data. These tests pin the behaviour
users rely on today, and that the real generator's output will have to keep.

apps/web had no test runner before this sprint (`"test"` just echoed "no tests
yet"). This sprint added vitest. `vitest.config.ts` is **byte-for-byte the same
as the AWS branch's** (`feature/upgrade-ci`), so the two branches merge cleanly.

### `roadmap.test.ts` (10 tests)

Covers `lib/priority.ts` (upgrade priority scoring) and the plan data behind
`getRoadmap()`.

| Test | Checks |
|---|---|
| Detail for every application | Ranking never sees `undefined` |
| Ranks every app once, most urgent first | Ranks are 1..n with no gaps, scores are descending, ties go to the less-ready app |
| Scores and factors stay in 0-100 | Six factors per app, and exactly two plain-language "drivers" |
| Weights add up to 100% | The model's weights stay consistent |
| Deprecated algorithm = worst crypto case | e.g. 3DES gives a crypto factor of 100, and the reason names it |
| Post-quantum-only crypto = no crypto risk | ML-KEM / ML-DSA gives 0 |
| Risk going up never lowers priority | Monotonic behaviour |
| Every app is in exactly one service group | The roadmap scope picker stays complete |
| Work items only reference real apps, in planned quarters, with valid dates | Org-wide items (e.g. the board review) may list no apps |
| Unique work item ids | |

### `simulator-scenarios.test.ts` (11 tests)

Covers `lib/simulator.ts` (the what-if model) and
`components/app/simulator/report.ts` (the downloadable HTML report), using
the real Northwind simulator data. The AWS branch has its own
`simulator.test.ts` with synthetic unit cases. This file is named differently
so the two sit side by side; both pass together (39 web tests on the merged
branch).

| Test | Checks |
|---|---|
| Flows connect nodes that exist | No broken links in the diagram |
| Opens on the recorded baseline | At baseline, every node and flow shows its recorded exposure, and readiness = 49 |
| More third-party exposure | Exposure never drops, and readiness falls |
| Third-party exposure weighs on the external zone | External nodes rise more than enterprise ones |
| Better controls and inventory | Exposure never rises, and readiness improves |
| Slider extremes (x2) | Exposure stays within 5-99 and readiness within 0-100 |
| Status thresholds | The 70/85 exposure and 50/75 readiness cut-offs |
| Report lists every node and flow | |
| Report escapes names | An org or node name like `<img onerror=...>` cannot inject markup into the exported file |
| Download file name | `quantinnel-simulation-YYYY-MM-DD` |

---

## D. CI and the AWS (Floci) integration (`ci-aws/`)

**Repo locations:** `.github/workflows/ci.yml`, `package.json`, `apps/web/package.json`, `package-lock.json`

### Files here

| File | What it is |
|---|---|
| `ci.yml` | The full CI workflow from the branch, with the new `e2e` job at the bottom |
| `package-changes.diff` | The `package.json` / lockfile changes (apply with `git apply`) |

#### Package changes

- Root `package.json`:
  - adds vitest as a dev dependency;
  - adds `"test:e2e": "vitest run --config e2e/vitest.config.ts"`;
  - adds `"typecheck:e2e": "tsc -p e2e/tsconfig.json"`.
- `apps/web/package.json`:
  - `"test"` goes from the "no tests yet" placeholder to `"vitest run"`;
  - adds vitest as a dev dependency.
- `package-lock.json`: 3 lines change, and no new packages are downloaded
  (vitest 2.1.9 was already installed for apps/api).

#### The `e2e` CI job (on this branch)

```
Postgres 16 service
-> npm ci + pip install decision-cortex requirements
-> db:migrate + db:seed (apps/api)
-> npm run typecheck:e2e
-> npm run test:e2e
```

It runs on `ubuntu-24.04` with a 20-minute timeout, the same pinning
conventions as the AWS CI. It's a standalone job with a plain Postgres service
**only because this branch's CI has no AWS emulator yet**.

### How it fits the AWS CI

The team's AWS CI is on **`feature/upgrade-ci`**, which isn't merged to `main`
yet. That branch runs the **Floci** emulator (RDS PostgreSQL, ElastiCache
Redis, Cognito, Verified Permissions, S3, SES, API Gateway, WAF) in a
`tests` job, and moves sign-in to Cognito.

The first version of this work would have broken there in three ways. All
three are fixed:

| Problem | Fix |
|---|---|
| The suite built apps/api by hand. On the AWS branch, apps/api also needs the Cognito, policy and rate-limit test doubles | The suite now builds apps/api with apps/api's own `useApp()`, which wires whatever that branch needs |
| Floci writes `DATABASE_URL` to `apps/api/.env.floci`, not the job environment | `e2e/vitest.config.ts` loads `.env` and then `.env.floci`, the same as apps/api's own tests |
| Both branches add `apps/web/vitest.config.ts` and `apps/web/test/simulator.test.ts` | The config is made identical to theirs, and my test is renamed `simulator-scenarios.test.ts` |

#### Verified against Floci

I merged this branch onto `feature/upgrade-ci` in a throwaway worktree. Then I
ran `cp .env.example .env`, `npm run floci:up`, `npm run db:seed` and
`npm run test:e2e`, the same steps as that branch's CI `tests` job.

- **All 12 cross-service tests passed** on Floci's emulated RDS database,
  with the Cognito-era auth routes.
- **All 39 web tests passed** (theirs plus mine).

The worktree and the emulator were removed afterwards.

#### When `feature/upgrade-ci` reaches main

1. Delete this branch's standalone `e2e` job.
2. Add these steps to the end of the AWS `tests` job. By that point Floci is
   already up, migrated and seeded:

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

#### Merge conflicts to expect

| File | Resolution |
|---|---|
| `.github/workflows/ci.yml` | Take the AWS version and add the steps above |
| `package.json` | Keep both sides' scripts (`test:e2e`, `typecheck:e2e` plus theirs) |
| `apps/web/package.json`, `package-lock.json` | Take the AWS branch's (it already has vitest) |
| `apps/decision-cortex/requirements.txt` | Take the chat backend's real list (the AWS branch only has a placeholder) |
| `SignInForm.tsx`, `DEVELOPER_GUIDE.md` | **Not caused by this work.** The AWS branch already conflicts with the chat branches here. Resolve `SignInForm.tsx` carefully: a crude resolution broke the web typecheck (`defaultEmail` prop) |

#### Windows note

If `npm run floci:up` fails with `set: -: invalid option` or
`$'\r': command not found`, the Floci shell scripts or `apps/api/.env` have
Windows (CRLF) line endings. Convert them to LF. CI is unaffected because it
checks out on Linux.
