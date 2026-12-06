"""The chat backend as a running process, the way apps/web talks to it.

Starts `python -m src.main` on a free port with production-style JWT auth,
the session check pointed at a stand-in apps/api (`GET /v1/me`), and the
scripted tool-using model from `scripted_llm.py`. Then drives it over real
HTTP: auth, the chat lifecycle, and a reply that went through the tool loop
into the MCP connectors.

What this adds over tests/chat/: the real entry point, env-var config,
startup checks (fail closed) and uvicorn, rather than objects wired up in the
test. The full cross-service run against the real apps/api lives in `e2e/` at
the repo root.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
SECRET = "e2e-secret-that-is-at-least-32-characters-long"
STARTUP_TIMEOUT = 30


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_jwt(sub: str, secret: str = SECRET, ttl: int = 3600) -> str:
    """Signed the way apps/api's signSessionJwt signs it."""
    now = int(time.time())
    claims = {"sub": sub, "sid": f"ses_{sub}", "jti": f"j_{sub}", "iat": now, "exp": now + ttl}
    signing_input = b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()) + "." + b64url(
        json.dumps(claims).encode()
    )
    sig = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{b64url(sig)}"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# --- a stand-in for apps/api's GET /v1/me ---------------------------------------------

class FakeApi:
    """Answers /v1/me from `sessions`: token -> (status, body). Unknown tokens are 401."""

    def __init__(self) -> None:
        self.sessions: dict[str, tuple[int, dict]] = {}
        self.calls: list[str] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                cookie = self.headers.get("Cookie", "")
                token = cookie.removeprefix("qi_session=")
                fake.calls.append(token)
                status, body = fake.sessions.get(token, (401, {"error": {"code": "unauthenticated"}}))
                payload = json.dumps(body).encode() if self.path == "/v1/me" else b"{}"
                self.send_response(status if self.path == "/v1/me" else 404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def sign_in(self, user_id: str, permissions: list[str] | None = None) -> str:
        token = make_jwt(user_id)
        perms = ["ai:invoke"] if permissions is None else permissions
        self.sessions[token] = (200, {"user": {"id": user_id}, "permissions": perms})
        return token

    def revoke(self, token: str) -> None:
        self.sessions.pop(token, None)

    def close(self) -> None:
        self.server.shutdown()


# --- the chat backend process ---------------------------------------------------------

def chat_env(tmp_path: Path, api_url: str, **overrides: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CHAT_", "BLUEDOLPHIN_", "LEANIX_"))}
    env.pop("SESSION_JWT_SECRET", None)
    env.update({
        "HOST": "127.0.0.1",
        "PORT": str(free_port()),
        "CHAT_ENV": "production",
        "CHAT_AUTH_PROVIDER": "jwt",
        "CHAT_AUTH_JWT_SECRET": SECRET,
        "CHAT_AUTH_API_URL": api_url,
        "CHAT_DATABASE_URL": f"sqlite:///{(tmp_path / 'chat.db').as_posix()}",
        "CHAT_LLM_PROVIDER": "tests.e2e.scripted_llm:ScriptedToolProvider",
        "PYTHONUNBUFFERED": "1",
    })
    env.update(overrides)
    return env


def start(env: dict[str, str]) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-m", "src.main"], cwd=ROOT, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )


def wait_until_healthy(proc: subprocess.Popen, base: str) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ""
            pytest.fail(f"chat backend exited with {proc.returncode} during startup:\n{out}")
        try:
            if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    pytest.fail("chat backend did not become healthy in time")


def stop(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture(scope="module")
def api() -> Iterator[FakeApi]:
    fake = FakeApi()
    yield fake
    fake.close()


@pytest.fixture(scope="module")
def chat(api: FakeApi, tmp_path_factory: pytest.TempPathFactory) -> Iterator[httpx.Client]:
    env = chat_env(tmp_path_factory.mktemp("chat"), api.url)
    base = f"http://127.0.0.1:{env['PORT']}"
    proc = start(env)
    try:
        wait_until_healthy(proc, base)
        with httpx.Client(base_url=base, timeout=60) as client:
            yield client
    finally:
        stop(proc)


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# --- startup fails closed -------------------------------------------------------------

@pytest.mark.parametrize("overrides", [
    {"CHAT_AUTH_JWT_SECRET": ""},                                   # no secret
    {"CHAT_AUTH_JWT_SECRET": "too-short"},                          # weak secret
    {"CHAT_AUTH_JWT_SECRET": "development-only-session-signing-key-change-me"},  # published dev key
    {"CHAT_AUTH_PROVIDER": "dev"},                                  # unauthenticated mode
])
def test_production_refuses_to_start_with_unsafe_auth(tmp_path, overrides):
    proc = start(chat_env(tmp_path, "http://127.0.0.1:9", **overrides))
    try:
        proc.wait(timeout=STARTUP_TIMEOUT)
    except subprocess.TimeoutExpired:
        stop(proc)
        pytest.fail(f"started with unsafe auth settings {overrides}")
    assert proc.returncode != 0


# --- auth at the door -----------------------------------------------------------------

def test_health_needs_no_token(chat):
    assert chat.get("/health").status_code == 200


@pytest.mark.parametrize("headers", [
    {},
    {"Authorization": "Bearer not-a-jwt"},
    {"Authorization": f"Bearer {make_jwt('usr_forger', secret='a-different-secret-of-32-characters!!')}"},
    {"Authorization": f"Bearer {make_jwt('usr_late', ttl=-10)}"},
])
def test_missing_forged_or_expired_tokens_are_401(chat, api, headers):
    before = len(api.calls)
    assert chat.get("/api/sessions", headers=headers).status_code == 401
    # Rejected locally: a bad signature never costs a call to apps/api.
    assert len(api.calls) == before


def test_revoked_session_is_401_even_with_a_valid_signature(chat, api):
    token = api.sign_in("usr_revoked")
    assert chat.get("/api/sessions", headers=auth(token)).status_code == 200
    api.revoke(token)
    assert chat.get("/api/sessions", headers=auth(token)).status_code == 401


def test_role_without_ai_invoke_is_403(chat, api):
    token = api.sign_in("usr_noai", permissions=["org:read"])
    resp = chat.post("/api/sessions", json={}, headers=auth(token))
    assert resp.status_code == 403


def test_apps_api_down_is_503_not_401(tmp_path):
    env = chat_env(tmp_path, f"http://127.0.0.1:{free_port()}")  # nothing listening
    base = f"http://127.0.0.1:{env['PORT']}"
    proc = start(env)
    try:
        wait_until_healthy(proc, base)
        resp = httpx.get(f"{base}/api/sessions", headers=auth(make_jwt("usr_x")), timeout=30)
        assert resp.status_code == 503
    finally:
        stop(proc)


# --- the chat, through the tools, into the connectors ---------------------------------

def test_chat_answers_from_the_mcp_connectors(chat, api):
    token = api.sign_in("usr_alice")
    session = chat.post("/api/sessions", json={"title": "Inventory"}, headers=auth(token))
    assert session.status_code == 201, session.text
    sid = session.json()["id"]

    turn = chat.post(f"/api/sessions/{sid}/messages", json={"content": "Which applications do we have?"},
                     headers=auth(token))
    assert turn.status_code == 200, turn.text
    body = turn.json()
    assert body["tools_used"] == ["fetch_applications"]
    reply = body["assistant"]["content"]
    assert reply.startswith("You have ") and "applications:" in reply

    deps = chat.post(f"/api/sessions/{sid}/messages", json={"content": "What depends on what?"},
                     headers=auth(token)).json()
    assert deps["tools_used"] == ["fetch_edges"]
    assert "dependencies" in deps["assistant"]["content"]

    stored = chat.get(f"/api/sessions/{sid}", headers=auth(token)).json()
    assert [m["role"] for m in stored["messages"]] == ["user", "assistant", "user", "assistant"]
    assert stored["messages"][1]["content"] == reply


def test_users_cannot_see_each_others_chats(chat, api):
    alice, bob = api.sign_in("usr_alice2"), api.sign_in("usr_bob2")
    sid = chat.post("/api/sessions", json={"title": "Private"}, headers=auth(alice)).json()["id"]

    assert chat.get(f"/api/sessions/{sid}", headers=auth(bob)).status_code == 404
    assert chat.post(f"/api/sessions/{sid}/messages", json={"content": "hi"}, headers=auth(bob)).status_code == 404
    assert chat.delete(f"/api/sessions/{sid}", headers=auth(bob)).status_code == 404
    assert all(s["id"] != sid for s in chat.get("/api/sessions", headers=auth(bob)).json())
    assert chat.get(f"/api/sessions/{sid}", headers=auth(alice)).status_code == 200


def test_session_lifecycle(chat, api):
    token = api.sign_in("usr_cycle")
    sid = chat.post("/api/sessions", json={}, headers=auth(token)).json()["id"]

    assert chat.patch(f"/api/sessions/{sid}", json={"title": "Renamed"}, headers=auth(token)).json()["title"] == "Renamed"
    assert chat.post(f"/api/sessions/{sid}/close", headers=auth(token)).json()["status"] == "closed"
    assert chat.post(f"/api/sessions/{sid}/messages", json={"content": "hello"}, headers=auth(token)).status_code == 409
    assert chat.post(f"/api/sessions/{sid}/reopen", headers=auth(token)).json()["status"] == "active"
    assert chat.post(f"/api/sessions/{sid}/messages", json={"content": "hello"}, headers=auth(token)).status_code == 200
    assert chat.delete(f"/api/sessions/{sid}", headers=auth(token)).status_code == 204
    assert chat.get(f"/api/sessions/{sid}", headers=auth(token)).status_code == 404
