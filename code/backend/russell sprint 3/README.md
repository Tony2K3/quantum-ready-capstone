# Sprint 3: Chat and MCP integration with Control Tower, plus end-to-end testing

| Folder | What it is | Commits | Branch |
|---|---|---|---|
| [`1-chat-auth-hardening/`](1-chat-auth-hardening/DOCS.md) | The chat backend verifies Control Tower's session JWT, re-checks the session with apps/api on every request, and refuses to start with unsafe auth settings | `4810818` (+ the auth part of `8bfe671`) | `feature/mcp-frontend-integration` |
| [`2-mcp-integration/`](2-mcp-integration/DOCS.md) | The chat assistant calls the MCP connector tools (BlueDolphin and LeanIX data) through a tool loop, with Anthropic and OpenAI tool calling | `0df7aaa` | `feature/mcp-frontend-integration` |
| [`3-chat-frontend-integration/`](3-chat-frontend-integration/DOCS.md) | The web app's chat proxy, the browser chat client, and the live assistant UI with past chats | `8bfe671`, `42c6437` | `feature/mcp-frontend-integration` |
| [`4-e2e-testing/`](4-e2e-testing/DOCS.md) | 56 tests covering 1-3 end to end, plus the CI job and AWS (Floci) CI alignment | `a3525b8`, `701f068` | `feature/e2e-ai-control-tower` (local, not pushed) |

Each folder has:

- the **final versions** of its files, laid out the way they sit in the repo;
- a `patches/` folder with its commits exactly as made, for `git am`;
- a `DOCS.md` explaining what the code does, how it works, its config, and
  how it's tested.

## How the pieces fit

```
Browser (qi_session cookie)
   |
   v
apps/web  /api/chat/*        ---- GET /v1/me ---->  apps/api (Control Tower Core)
   |  (3: chat frontend)                            session live? has ai:invoke?
   |  Authorization: Bearer <JWT>
   v
decision-cortex chat backend ---- GET /v1/me ---->  apps/api
   |  (1: auth hardening: verifies the JWT itself, then re-checks the session)
   v
LLM tool loop  -->  MCP connector tools  -->  BlueDolphin / LeanIX
   (2: MCP integration)

4: E2E testing runs this whole path for real: real apps/api on Postgres or the
AWS Floci emulator, the real decision-cortex process, the real web proxy.
```

## Applying to the repo

Both repo branches already hold everything. To rebuild them elsewhere, apply
the patches in order:

1. `3-chat-frontend-integration/patches/0001-*` (`8bfe671`)
2. `3-chat-frontend-integration/patches/0002-*` (`42c6437`)
3. `2-mcp-integration/patches/*` (`0df7aaa`)
4. `1-chat-auth-hardening/patches/*` (`4810818`)
5. `4-e2e-testing/patches/*` (`a3525b8`, `701f068`)

Apply them on top of the chat backend (`feature/chatbackend`), the MCP server
(`feature/mpc-connector`) and the client UI (`feature/client-ui-changes`),
merged together. The MCP server and chat backend come from an earlier sprint
and aren't included here.

## Not covered yet

- **Roadmap generator and simulator backends.** decision-cortex doesn't have
  them yet. The tests cover the web logic and the data contract the generator
  will consume.
- **A real browser.** Nothing runs through a browser yet; Playwright would add
  that later.
- **Live BlueDolphin and LeanIX.** The connectors run on sample data.
- **The AWS CI.** It's on the unmerged `feature/upgrade-ci` branch. The E2E
  tests were verified against its Floci emulator; see
  `4-e2e-testing/DOCS.md`, section D, for the merge steps.
