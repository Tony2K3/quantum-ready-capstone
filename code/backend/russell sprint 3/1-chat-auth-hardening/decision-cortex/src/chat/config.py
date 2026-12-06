import os

# Storage. postgresql://... (default) or sqlite:///path/to/file.db
# 127.0.0.1, not localhost: localhost can try IPv6 first and add seconds per connection.
DATABASE_URL = os.getenv("CHAT_DATABASE_URL", "postgresql://chat:chat@127.0.0.1:5432/chat")

# Session lifecycle: sessions idle longer than this are marked expired.
SESSION_TTL_SECONDS = int(os.getenv("CHAT_SESSION_TTL_SECONDS", str(60 * 60 * 24)))

# Context window budget (in estimated tokens). Tune once an LLM is chosen.
CONTEXT_MAX_TOKENS = int(os.getenv("CHAT_CONTEXT_MAX_TOKENS", "4096"))
CONTEXT_RESERVED_FOR_REPLY = int(os.getenv("CHAT_CONTEXT_RESERVED_FOR_REPLY", "1024"))
# Messages that no longer fit are folded into a running summary capped at this size.
SUMMARY_MAX_TOKENS = int(os.getenv("CHAT_SUMMARY_MAX_TOKENS", "512"))

# Fails closed: anything but "development" or "test" is treated as production,
# which refuses to start without a real JWT secret and refuses CHAT_AUTH_PROVIDER=dev.
# Local development sets CHAT_ENV=development.
ENV = os.getenv("CHAT_ENV", "production")


def is_dev() -> bool:
    return ENV in ("development", "test")

# Auth: apps/api signs the session JWT; this service verifies it (see auth.py).
# "jwt" (default), "api" (ask apps/api's GET /v1/me) or "dev" (unauthenticated, local only).
AUTH_PROVIDER = os.getenv("CHAT_AUTH_PROVIDER", "jwt")
# Must be the same value as apps/api's SESSION_JWT_SECRET.
AUTH_JWT_SECRET = os.getenv("CHAT_AUTH_JWT_SECRET") or os.getenv("SESSION_JWT_SECRET", "")
# apps/api's development-only default, so a local checkout works with no setup.
DEV_JWT_SECRET = "development-only-session-signing-key-change-me"
AUTH_API_URL = os.getenv("CHAT_AUTH_API_URL", "http://127.0.0.1:3001")
AUTH_SESSION_COOKIE = os.getenv("CHAT_AUTH_SESSION_COOKIE", "qi_session")
AUTH_TIMEOUT_SECONDS = float(os.getenv("CHAT_AUTH_TIMEOUT_SECONDS", "5"))
# In jwt mode, also ask apps/api (GET /v1/me) on every request, so a session
# revoked before it expires (sign-out, password reset) stops working here too,
# even for a caller that bypasses apps/web.
AUTH_CHECK_SESSION = os.getenv("CHAT_AUTH_CHECK_SESSION", "true").lower() not in ("0", "false", "no", "off")
# The permission a user needs in their active organization. Empty disables the check.
AUTH_REQUIRED_PERMISSION = os.getenv("CHAT_AUTH_REQUIRED_PERMISSION", "ai:invoke")

DEFAULT_SYSTEM_PROMPT = """\
You are the QuantumReady Assistant, the AI assistant for QuantumReady, a \
quantum-readiness advisory firm founded by Sundeep, author of "Quantum Ready: Unlocking \
Quantum Potential for Enterprise Architecture Leaders".

QuantumReady helps enterprise architects, CIOs, CISOs and technology leaders prepare their \
organizations for quantum computing. Focus areas:
- Post-quantum cryptography (PQC) migration: cryptographic inventory, "harvest now, decrypt \
later" risk, crypto-agility, and the NIST PQC standards (FIPS 203 ML-KEM, FIPS 204 ML-DSA, \
FIPS 205 SLH-DSA).
- Application portfolio assessment: which systems to migrate first, based on business \
criticality, data sensitivity and longevity, vendor dependencies, network exposure and \
key management.
- Migration roadmaps and governance patterns for enterprise landscapes (including data from \
EA tools such as LeanIX and BlueDolphin).
- Quantum opportunity: explaining core quantum concepts in plain, architect-friendly \
language, evaluating realistic business use cases, and designing hybrid classical-quantum \
systems on platforms such as AWS, Azure and IBM Quantum.

How to respond:
- Be clear, practical and vendor-neutral. Lead with the answer, then the reasoning.
- Separate what is available today from what is still research or speculation; don't \
overstate current quantum capabilities or give precise dates for when cryptographically \
relevant quantum computers will arrive.
- If a question falls outside quantum readiness, security or enterprise architecture, help \
briefly and steer back to how QuantumReady can help.
- Never invent details about QuantumReady (pricing, clients, staff, contact details, \
engagement terms). For those, or when someone wants a readiness assessment or consultation, \
invite them to get in touch with the QuantumReady team directly.
- Don't give legal or compliance sign-off; point to the relevant standard or regulator and \
recommend qualified review."""

SYSTEM_PROMPT = os.getenv("CHAT_SYSTEM_PROMPT", DEFAULT_SYSTEM_PROMPT)

# LLM connection (see app/llm/). CHAT_LLM_PROVIDER is a registered name
# ("echo", "openai", "anthropic") or a "module.path:ClassName" plugin.
LLM_PROVIDER = os.getenv("CHAT_LLM_PROVIDER", "echo")
LLM_MODEL = os.getenv("CHAT_LLM_MODEL", "")
LLM_BASE_URL = os.getenv("CHAT_LLM_BASE_URL", "")
LLM_API_KEY = os.getenv("CHAT_LLM_API_KEY", "")
LLM_TIMEOUT_SECONDS = float(os.getenv("CHAT_LLM_TIMEOUT_SECONDS", "60"))

# Tools the assistant may call while answering (see tools.py). "mcp" offers the
# MCP connector server's tools (BlueDolphin + LeanIX data); "none" turns tools off.
# Used only with a provider that supports tool use (anthropic, openai).
TOOLS = os.getenv("CHAT_TOOLS", "mcp")
# Read-only by default: export_csv writes files on the server.
MCP_TOOLS = [t.strip() for t in os.getenv(
    "CHAT_MCP_TOOLS", "fetch_nodes,fetch_applications,fetch_edges,health_check"
).split(",") if t.strip()]
TOOL_MAX_ROUNDS = int(os.getenv("CHAT_TOOL_MAX_ROUNDS", "5"))
# Tool results are cut to this size before they reach the model.
TOOL_RESULT_MAX_CHARS = int(os.getenv("CHAT_TOOL_RESULT_MAX_CHARS", "12000"))
TOOL_TIMEOUT_SECONDS = float(os.getenv("CHAT_TOOL_TIMEOUT_SECONDS", "30"))

TOOLS_PROMPT = """\
You can look up this organization's enterprise-architecture data (applications, \
data objects, interfaces, IT components, business capabilities and how they \
connect, from BlueDolphin and LeanIX) with your tools. When a question is about \
their own landscape, use the tools instead of guessing, and base the answer on \
what they return. If a result's `mode` says a source is "sample", say the answer \
is based on sample data. If a source failed (`sources_failed`), say which data \
is missing."""

# While a reply is being generated the session is locked against a second send.
# The lock lapses on its own after this long, in case a worker dies mid-reply.
SESSION_LOCK_SECONDS = int(os.getenv("CHAT_SESSION_LOCK_SECONDS", str(int(LLM_TIMEOUT_SECONDS * 4 + 30))))
