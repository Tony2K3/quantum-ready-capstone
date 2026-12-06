/**
 * The door between the browser and the chat backend (apps/decision-cortex).
 *
 * The browser holds the API's session JWT in the HttpOnly `qi_session` cookie
 * and never sees it. This route, running server-side:
 *
 *   1. Asks apps/api's `GET /v1/me` whether that session is still live and
 *      allowed to use the assistant (`ai:invoke`). The chat backend can check
 *      the JWT's signature and expiry on its own, but only apps/api knows about
 *      a session revoked early (sign-out, password reset) or a role without
 *      the permission.
 *   2. Forwards the call to the chat backend with the same JWT as
 *      `Authorization: Bearer <jwt>`. The chat backend verifies it with the
 *      shared `SESSION_JWT_SECRET` and scopes every chat to the token's `sub`.
 *
 * `/api/chat/sessions/abc/messages` here becomes
 * `${CHAT_API_BASE_URL}/api/sessions/abc/messages` upstream. Only `sessions`
 * routes are forwarded. Errors come back in the same `{error: {code, message}}`
 * envelope apps/api uses, so `lib/api.ts` handles both alike.
 */

import { NextResponse, type NextRequest } from "next/server";

import { SESSION_COOKIE } from "@/lib/session-cookie";

const API_BASE_URL = (process.env.API_BASE_URL ?? "http://127.0.0.1:3001").replace(/\/$/, "");
const API_TIMEOUT_MS = Number(process.env.API_TIMEOUT_MS ?? 8000);
const CHAT_API_BASE_URL = (process.env.CHAT_API_BASE_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
// A reply waits on the LLM, so this is far longer than the API's timeout.
const CHAT_API_TIMEOUT_MS = Number(process.env.CHAT_API_TIMEOUT_MS ?? 120000);
const WEB_ORIGIN = process.env.NEXT_PUBLIC_WEB_ORIGIN ?? "http://localhost:3000";

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
const AI_PERMISSION = "ai:invoke";

function envelope(status: number, code: string, message: string) {
  return NextResponse.json({ error: { code, message } }, { status });
}

async function fetchWithTimeout(url: string, init: RequestInit, timeoutMs: number): Promise<Response> {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), timeoutMs);
  try {
    return await fetch(url, { ...init, cache: "no-store", redirect: "manual", signal: abort.signal });
  } finally {
    clearTimeout(timer);
  }
}

function isTimeout(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError";
}

/** Null when the session may use the assistant; otherwise the response to send. */
async function checkSession(token: string): Promise<Response | null> {
  let response: Response;
  try {
    response = await fetchWithTimeout(
      `${API_BASE_URL}/v1/me`,
      { headers: { cookie: `${SESSION_COOKIE}=${token}`, origin: WEB_ORIGIN } },
      API_TIMEOUT_MS,
    );
  } catch (error) {
    // An outage is "try again", never "sign in again" (see app/api/[...path]).
    return isTimeout(error)
      ? envelope(504, "store_unavailable", "The service did not respond in time. Please try again shortly.")
      : envelope(502, "store_unavailable", "The service is unreachable. Please try again shortly.");
  }

  if (response.status === 401) return envelope(401, "unauthenticated", "Please sign in again.");
  if (!response.ok) {
    return envelope(502, "store_unavailable", "We could not verify your session just now. Please try again shortly.");
  }

  const me = (await response.json().catch(() => null)) as { permissions?: unknown } | null;
  const permissions = Array.isArray(me?.permissions) ? me.permissions : [];
  if (!permissions.includes(AI_PERMISSION)) {
    return envelope(403, "forbidden", "Your role does not include the assistant in this organization.");
  }
  return null;
}

/** The chat backend reports errors as `{detail}`; reshape them into the API's envelope. */
async function relayError(upstream: Response): Promise<Response> {
  const payload = (await upstream.json().catch(() => null)) as { detail?: unknown } | null;
  const detail = typeof payload?.detail === "string" ? payload.detail : null;

  const status = upstream.status;
  const code =
    status === 401
      ? "unauthenticated"
      : status === 404
        ? "not_found"
        : status === 409
          ? "conflict"
          : status === 422 || status === 400
            ? "invalid_request"
            : status >= 500
              ? "assistant_unavailable"
              : "unknown_error";
  const message =
    status >= 500
      ? "The assistant is unavailable right now. Please try again shortly."
      : (detail ?? `The request failed (${status}).`);
  return envelope(status, code, message);
}

async function proxy(request: NextRequest, path: string[]): Promise<Response> {
  const method = request.method.toUpperCase();

  if (!SAFE_METHODS.has(method)) {
    const origin = request.headers.get("origin");
    if (origin !== null && origin !== WEB_ORIGIN) {
      return envelope(403, "csrf_failed", "That request did not come from an allowed origin.");
    }
  }

  if (path[0] !== "sessions" || path.some((part) => part === "" || part === "." || part === "..")) {
    return envelope(404, "not_found", "No such chat route.");
  }

  const token = request.cookies.get(SESSION_COOKIE)?.value;
  if (!token) return envelope(401, "unauthenticated", "Please sign in again.");

  const denied = await checkSession(token);
  if (denied) return denied;

  const target = new URL(`${CHAT_API_BASE_URL}/api/${path.map(encodeURIComponent).join("/")}`);
  target.search = request.nextUrl.search;

  const headers = new Headers({ authorization: `Bearer ${token}`, accept: "application/json" });
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);

  const body = SAFE_METHODS.has(method) ? undefined : await request.text();

  let upstream: Response;
  try {
    upstream = await fetchWithTimeout(
      target.toString(),
      { method, headers, body: body === "" ? undefined : body },
      CHAT_API_TIMEOUT_MS,
    );
  } catch (error) {
    return isTimeout(error)
      ? envelope(504, "assistant_unavailable", "The assistant took too long to answer. Please try again.")
      : envelope(502, "assistant_unavailable", "The assistant is unreachable. Please try again shortly.");
  }

  if (!upstream.ok) return relayError(upstream);
  if (upstream.status === 204) return new Response(null, { status: 204 });

  return new Response(await upstream.arrayBuffer(), {
    status: upstream.status,
    headers: { "content-type": upstream.headers.get("content-type") ?? "application/json" },
  });
}

type Context = { params: { path: string[] } };

export async function GET(request: NextRequest, { params }: Context) {
  return proxy(request, params.path);
}

export async function POST(request: NextRequest, { params }: Context) {
  return proxy(request, params.path);
}

export async function PATCH(request: NextRequest, { params }: Context) {
  return proxy(request, params.path);
}

export async function DELETE(request: NextRequest, { params }: Context) {
  return proxy(request, params.path);
}

export const dynamic = "force-dynamic";
