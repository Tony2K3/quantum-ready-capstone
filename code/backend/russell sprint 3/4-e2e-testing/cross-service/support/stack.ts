/**
 * Brings up the Control Tower stack the AI features run on, for real:
 *
 *   apps/api          in-process (buildApp), listening on a free port, real Postgres
 *   decision-cortex   `python -m src.main` as a child process, production-style JWT
 *                     auth with the session check pointed at the apps/api above
 *   apps/web proxy    the `/api/chat/*` route handler, imported and called directly
 *                     with real NextRequests (no `next dev` needed)
 *
 * The chat backend uses `tests.e2e.scripted_llm:ScriptedToolProvider`, a
 * deterministic model that calls the MCP connector tools, so a reply proves
 * the whole path ran: browser cookie -> web proxy -> apps/api session check ->
 * decision-cortex JWT + session check -> tool loop -> connectors.
 *
 * Needs `DATABASE_URL` (migrated and seeded, as for apps/api's tests) and a
 * Python with apps/decision-cortex's requirements. Without either, the suites
 * SKIP loudly rather than pass having checked nothing.
 */

import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import { existsSync, mkdtempSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";

import { afterAll, beforeAll, describe, vi } from "vitest";

import type { Harness } from "../../apps/api/test/support/harness";

type HarnessModule = typeof import("../../apps/api/test/support/harness");

export const REPO_ROOT = path.resolve(__dirname, "../..");
export const CORTEX_DIR = path.join(REPO_ROOT, "apps/decision-cortex");
export const WEB_ORIGIN = "http://localhost:3000";

// Shared by apps/api (signs the session JWT) and decision-cortex (verifies it).
// Set before apps/api loads its config (in useStack's beforeAll).
export const JWT_SECRET = "e2e-shared-session-signing-secret-0123456789";
process.env.SESSION_JWT_SECRET = JWT_SECRET;
process.env.CORS_ORIGINS = WEB_ORIGIN;

function findPython(): string | null {
  const candidates = [
    process.env.E2E_PYTHON,
    path.join(CORTEX_DIR, ".venv/Scripts/python.exe"),
    path.join(CORTEX_DIR, ".venv/bin/python"),
    "python3",
    "python",
  ].filter((candidate): candidate is string => Boolean(candidate));

  for (const candidate of candidates) {
    if (candidate.includes(path.sep) && !existsSync(candidate)) continue;
    const probe = spawnSync(candidate, ["-c", "import fastapi, mcp, uvicorn, httpx"], { cwd: CORTEX_DIR });
    if (probe.status === 0) return candidate;
  }
  return null;
}

const hasDatabase = Boolean(process.env.DATABASE_URL);
export const PYTHON = findPython();

const missing = [
  !hasDatabase && "DATABASE_URL (see apps/api/README.md)",
  !PYTHON && "a Python with apps/decision-cortex/requirements.txt installed (or set E2E_PYTHON)",
].filter(Boolean);

if (missing.length > 0) {
  // eslint-disable-next-line no-console
  console.warn(`\n[e2e] SKIPPING the cross-service suites. Missing: ${missing.join("; ")}.\n`);
}

/** describe() that skips, visibly, when the stack cannot be started. */
export const describeE2E = missing.length === 0 ? describe : describe.skip;

// apps/api's own test harness. Its useApp() is the one place that knows how to
// build the app for tests (on the AWS branch it also wires the Cognito, policy
// and rate-limit test doubles), so the stack reuses it rather than copying it.
// Loaded only when the suite will run: importing apps/api opens its database
// pool, which throws without DATABASE_URL.
const harnessModule: HarnessModule | null =
  missing.length === 0 ? await import("../../apps/api/test/support/harness") : null;

export async function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : 0;
      server.close(() => resolve(port));
    });
  });
}

async function waitForHealthy(url: string, child: ChildProcess, output: () => string, timeoutMs = 30_000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) {
      throw new Error(`decision-cortex exited with ${child.exitCode} during startup:\n${output()}`);
    }
    try {
      const response = await fetch(url);
      if (response.ok) return;
    } catch {
      // not listening yet
    }
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  throw new Error(`decision-cortex did not become healthy at ${url}:\n${output()}`);
}

export interface CortexProcess {
  url: string;
  stop(): Promise<void>;
}

/** Start the chat backend, checking sessions against `apiUrl`. */
export async function startCortex(apiUrl: string): Promise<CortexProcess> {
  if (!PYTHON) throw new Error("No Python available for decision-cortex");
  const port = await freePort();
  const env: NodeJS.ProcessEnv = {};
  for (const [key, value] of Object.entries(process.env)) {
    // Start from a clean slate: no live connector credentials, no stray chat config.
    if (/^(CHAT_|BLUEDOLPHIN_|LEANIX_)/.test(key)) continue;
    env[key] = value;
  }
  Object.assign(env, {
    HOST: "127.0.0.1",
    PORT: String(port),
    PYTHONUNBUFFERED: "1",
    CHAT_ENV: "production", // exercise the fail-closed production path, not the dev shortcuts
    CHAT_AUTH_PROVIDER: "jwt",
    CHAT_AUTH_JWT_SECRET: JWT_SECRET,
    CHAT_AUTH_API_URL: apiUrl,
    CHAT_DATABASE_URL: `sqlite:///${path.join(mkdtempSync(path.join(tmpdir(), "qi-e2e-chat-")), "chat.db").replace(/\\/g, "/")}`,
    CHAT_LLM_PROVIDER: "tests.e2e.scripted_llm:ScriptedToolProvider",
  });

  let output = "";
  const child = spawn(PYTHON, ["-m", "src.main"], { cwd: CORTEX_DIR, env, stdio: ["ignore", "pipe", "pipe"] });
  child.stdout?.on("data", (chunk) => (output += chunk));
  child.stderr?.on("data", (chunk) => (output += chunk));

  const url = `http://127.0.0.1:${port}`;
  try {
    await waitForHealthy(`${url}/health`, child, () => output);
  } catch (error) {
    child.kill();
    throw error;
  }

  return {
    url,
    stop: () =>
      new Promise<void>((resolve) => {
        if (child.exitCode !== null) return resolve();
        child.once("exit", () => resolve());
        child.kill();
      }),
  };
}

type RouteModule = typeof import("../../apps/web/app/api/chat/[...path]/route");

/**
 * The web app's chat proxy, loaded with its upstreams pointed at this stack.
 * The route reads its env at import, so each call gets a fresh module.
 */
export async function loadChatProxy(env: { apiUrl: string; chatUrl: string }): Promise<RouteModule> {
  process.env.API_BASE_URL = env.apiUrl;
  process.env.CHAT_API_BASE_URL = env.chatUrl;
  process.env.NEXT_PUBLIC_WEB_ORIGIN = WEB_ORIGIN;
  process.env.CHAT_API_TIMEOUT_MS = "60000";
  vi.resetModules();
  return import("../../apps/web/app/api/chat/[...path]/route");
}

export interface Stack {
  harness: Harness;
  /** apps/api's test helpers (createUserWithOrg, addMemberWithRole, ...). */
  api: HarnessModule;
  apiUrl: string;
  cortex: CortexProcess;
  proxy: RouteModule;
}

/** The whole stack, once per suite file. */
export function useStack(): Stack {
  const stack = {} as Stack;

  if (!harnessModule) return stack; // describeE2E skips; nothing to start
  stack.api = harnessModule;
  // Registers apps/api's own beforeAll (build + ready) and afterAll (close),
  // which run before and after the hooks below.
  const harness = harnessModule.useApp();
  stack.harness = harness;

  beforeAll(async () => {
    await harness.app.listen({ port: 0, host: "127.0.0.1" });
    const address = harness.app.server.address();
    const port = typeof address === "object" && address ? address.port : 0;
    stack.apiUrl = `http://127.0.0.1:${port}`;
    stack.cortex = await startCortex(stack.apiUrl);
    stack.proxy = await loadChatProxy({ apiUrl: stack.apiUrl, chatUrl: stack.cortex.url });
  }, 60_000);

  afterAll(async () => {
    await stack.cortex?.stop();
  });

  return stack;
}
