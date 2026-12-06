/**
 * The AI assistant end to end, across Control Tower Core and the AI service.
 *
 * Every request here takes the path a browser's does: a real apps/api session
 * (signup -> verify -> login -> organization), its `qi_session` cookie handed
 * to the web app's chat proxy, which checks the session with apps/api and
 * forwards the JWT to the running decision-cortex, which verifies it, checks
 * the session again, runs the tool loop and calls the MCP connectors.
 *
 * See support/stack.ts for how the stack is started, and README.md for how to
 * run it.
 */

import { createHmac, randomUUID } from "node:crypto";

import { NextRequest } from "next/server";
import { expect, it } from "vitest";

import { describeE2E, freePort, JWT_SECRET, loadChatProxy, useStack, WEB_ORIGIN, type Stack } from "./support/stack";

type Method = "GET" | "POST" | "PATCH" | "DELETE";

interface CallOptions {
  cookie?: string;
  body?: unknown;
  origin?: string | null;
  proxy?: Stack["proxy"];
}

interface Result {
  status: number;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  json: any;
}

/** One request to apps/web's `/api/chat/*`, as the browser would send it. */
async function viaWeb(stack: Stack, method: Method, route: string, options: CallOptions = {}): Promise<Result> {
  const headers = new Headers();
  if (options.cookie) headers.set("cookie", options.cookie);
  const origin = options.origin === undefined ? WEB_ORIGIN : options.origin;
  if (origin) headers.set("origin", origin);
  if (options.body !== undefined) headers.set("content-type", "application/json");

  const request = new NextRequest(`${WEB_ORIGIN}/api/chat/${route}`, {
    method,
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  const segments = route.split("?")[0]!.split("/");
  const handler = (options.proxy ?? stack.proxy)[method];
  const response = await handler(request, { params: { path: segments } });
  const text = await response.text();
  return { status: response.status, json: text ? JSON.parse(text) : null };
}

/** Straight to decision-cortex with the bearer JWT, skipping the web proxy. */
async function direct(stack: Stack, method: Method, route: string, token: string, body?: unknown): Promise<Result> {
  const response = await fetch(`${stack.cortex.url}/api/${route}`, {
    method,
    headers: {
      authorization: `Bearer ${token}`,
      ...(body === undefined ? {} : { "content-type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  return { status: response.status, json: text ? JSON.parse(text) : null };
}

function jwtOf(cookie: string): string {
  return cookie.slice(cookie.indexOf("=") + 1);
}

function b64url(value: string | Buffer): string {
  return Buffer.from(value).toString("base64url");
}

/** A well-formed HS256 session JWT, signed however the caller likes. */
function mintJwt(claims: Record<string, unknown>, secret = JWT_SECRET): string {
  const now = Math.floor(Date.now() / 1000);
  const input = `${b64url(JSON.stringify({ alg: "HS256", typ: "JWT" }))}.${b64url(
    JSON.stringify({ sid: `ses_${randomUUID()}`, jti: randomUUID(), iat: now, exp: now + 3600, ...claims }),
  )}`;
  return `${input}.${createHmac("sha256", secret).update(input).digest("base64url")}`;
}

describeE2E("AI assistant across apps/web, apps/api and decision-cortex", () => {
  const stack = useStack();
  const createUserWithOrg: Stack["api"]["createUserWithOrg"] = (...args) => stack.api.createUserWithOrg(...args);
  const createSignedInUser: Stack["api"]["createSignedInUser"] = (...args) => stack.api.createSignedInUser(...args);
  const addMemberWithRole: Stack["api"]["addMemberWithRole"] = (...args) => stack.api.addMemberWithRole(...args);

  it("answers a signed-in member from the MCP connectors, end to end", async () => {
    const owner = await createUserWithOrg(stack.harness, "e2e-owner");

    const created = await viaWeb(stack, "POST", "sessions", { cookie: owner.cookie, body: { title: "Inventory" } });
    expect(created.status).toBe(201);
    const sessionId = created.json.id as string;

    const turn = await viaWeb(stack, "POST", `sessions/${sessionId}/messages`, {
      cookie: owner.cookie,
      body: { content: "Which applications do we have?" },
    });
    expect(turn.status).toBe(200);
    expect(turn.json.tools_used).toEqual(["fetch_applications"]);
    // Only the connector data could produce this: the model saw the tool result.
    expect(turn.json.assistant.content).toMatch(/^You have \d+ applications: .+\.$/);

    const deps = await viaWeb(stack, "POST", `sessions/${sessionId}/messages`, {
      cookie: owner.cookie,
      body: { content: "What depends on what?" },
    });
    expect(deps.json.tools_used).toEqual(["fetch_edges"]);

    const listed = await viaWeb(stack, "GET", "sessions", { cookie: owner.cookie });
    expect(listed.status).toBe(200);
    expect(listed.json.map((chat: { id: string }) => chat.id)).toContain(sessionId);

    const history = await viaWeb(stack, "GET", `sessions/${sessionId}`, { cookie: owner.cookie });
    expect(history.json.messages.map((m: { role: string }) => m.role)).toEqual([
      "user",
      "assistant",
      "user",
      "assistant",
    ]);
    expect(history.json.messages[1].content).toBe(turn.json.assistant.content);
  });

  it.each(["readonly", "enterprise_architect", "cso", "cto"])(
    "lets the %s role use the assistant (ai:invoke is baseline)",
    async (role) => {
      const owner = await createUserWithOrg(stack.harness, "e2e-roles-owner");
      const member = await addMemberWithRole(stack.harness, owner, role, `e2e-${role}`);
      const created = await viaWeb(stack, "POST", "sessions", { cookie: member.cookie, body: {} });
      expect(created.status).toBe(201);
    },
  );

  it("keeps chats private between members of the same organization", async () => {
    const owner = await createUserWithOrg(stack.harness, "e2e-private-owner");
    const member = await addMemberWithRole(stack.harness, owner, "readonly", "e2e-private-member");
    const chat = await viaWeb(stack, "POST", "sessions", { cookie: owner.cookie, body: { title: "Board prep" } });

    for (const [method, route, body] of [
      ["GET", `sessions/${chat.json.id}`, undefined],
      ["POST", `sessions/${chat.json.id}/messages`, { content: "show me" }],
      ["DELETE", `sessions/${chat.json.id}`, undefined],
    ] as const) {
      const result = await viaWeb(stack, method, route, { cookie: member.cookie, body });
      expect(result.status, `${method} ${route}`).toBe(404);
      expect(result.json.error.code).toBe("not_found");
    }
    const memberChats = await viaWeb(stack, "GET", "sessions", { cookie: member.cookie });
    expect(memberChats.json.map((c: { id: string }) => c.id)).not.toContain(chat.json.id);
  });

  it("refuses a user without ai:invoke (no organization) at both hops", async () => {
    const loner = await createSignedInUser(stack.harness, "e2e-no-org");

    const web = await viaWeb(stack, "POST", "sessions", { cookie: loner.cookie, body: {} });
    expect(web.status).toBe(403);
    expect(web.json.error.code).toBe("forbidden");

    // Going around the proxy gets no further.
    const cortex = await direct(stack, "POST", "sessions", jwtOf(loner.cookie), {});
    expect(cortex.status).toBe(403);
  });

  it("cuts off chat access at both hops once the user signs out", async () => {
    const owner = await createUserWithOrg(stack.harness, "e2e-signout");
    const chat = await viaWeb(stack, "POST", "sessions", { cookie: owner.cookie, body: {} });
    expect(chat.status).toBe(201);

    const logout = await stack.harness.app.inject({
      method: "POST",
      url: "/v1/auth/logout",
      headers: { cookie: owner.cookie },
    });
    expect(logout.statusCode).toBe(200);

    // The JWT's signature and expiry are still valid; only the session check knows.
    const web = await viaWeb(stack, "GET", `sessions/${chat.json.id}`, { cookie: owner.cookie });
    expect(web.status).toBe(401);
    const cortex = await direct(stack, "GET", `sessions/${chat.json.id}`, jwtOf(owner.cookie));
    expect(cortex.status).toBe(401);
  });

  it("rejects tokens apps/api never issued", async () => {
    const owner = await createUserWithOrg(stack.harness, "e2e-forgery");

    // Right secret, but no such session: the session check catches it.
    const unissued = mintJwt({ sub: owner.userId });
    expect((await direct(stack, "GET", "sessions", unissued)).status).toBe(401);

    // Wrong secret: rejected on the signature alone.
    const forged = mintJwt({ sub: owner.userId }, "an-attacker-chosen-secret-of-32-chars!");
    expect((await direct(stack, "GET", "sessions", forged)).status).toBe(401);
    expect((await viaWeb(stack, "GET", "sessions", { cookie: `qi_session=${forged}` })).status).toBe(401);
  });

  it("guards the proxy: no cookie, foreign origin, unknown routes", async () => {
    const owner = await createUserWithOrg(stack.harness, "e2e-guards");

    const anonymous = await viaWeb(stack, "GET", "sessions");
    expect(anonymous.status).toBe(401);
    expect(anonymous.json.error.code).toBe("unauthenticated");

    const csrf = await viaWeb(stack, "POST", "sessions", {
      cookie: owner.cookie,
      origin: "https://evil.example",
      body: {},
    });
    expect(csrf.status).toBe(403);
    expect(csrf.json.error.code).toBe("csrf_failed");

    for (const route of ["health", "sessions/../health", "admin/sessions"]) {
      const result = await viaWeb(stack, "GET", route, { cookie: owner.cookie });
      expect(result.status, route).toBe(404);
    }
  });

  it("relays chat backend errors in apps/api's error envelope", async () => {
    const owner = await createUserWithOrg(stack.harness, "e2e-envelope");

    const missing = await viaWeb(stack, "GET", "sessions/does-not-exist", { cookie: owner.cookie });
    expect(missing.status).toBe(404);
    expect(missing.json.error.code).toBe("not_found");

    const chat = await viaWeb(stack, "POST", "sessions", { cookie: owner.cookie, body: {} });
    await viaWeb(stack, "POST", `sessions/${chat.json.id}/close`, { cookie: owner.cookie });
    const closed = await viaWeb(stack, "POST", `sessions/${chat.json.id}/messages`, {
      cookie: owner.cookie,
      body: { content: "still there?" },
    });
    expect(closed.status).toBe(409);
    expect(closed.json.error.code).toBe("conflict");

    const reopened = await viaWeb(stack, "POST", `sessions/${chat.json.id}/reopen`, { cookie: owner.cookie });
    expect(reopened.json.status).toBe("active");
  });

  it("reports an outage as 'try again', never as 'sign in again'", async () => {
    const owner = await createUserWithOrg(stack.harness, "e2e-outage");
    const deadPort = await freePort();

    const cortexDown = await loadChatProxy({ apiUrl: stack.apiUrl, chatUrl: `http://127.0.0.1:${deadPort}` });
    const noAssistant = await viaWeb(stack, "POST", "sessions", { cookie: owner.cookie, body: {}, proxy: cortexDown });
    expect(noAssistant.status).toBe(502);
    expect(noAssistant.json.error.code).toBe("assistant_unavailable");

    const apiDown = await loadChatProxy({ apiUrl: `http://127.0.0.1:${deadPort}`, chatUrl: stack.cortex.url });
    const noApi = await viaWeb(stack, "POST", "sessions", { cookie: owner.cookie, body: {}, proxy: apiDown });
    expect(noApi.status).toBe(502);
    expect(noApi.json.error.code).toBe("store_unavailable");
  });
});
