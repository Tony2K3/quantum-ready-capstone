"""A deterministic, tool-using stand-in for a real model, for end-to-end tests.

The cross-service suite (`e2e/` at the repo root) starts the real chat
backend as a separate process with

    CHAT_LLM_PROVIDER=tests.e2e.scripted_llm:ScriptedToolProvider

so a chat turn goes through the real tool loop and the real MCP connector
tools without an API key or network. It behaves like a model that always
looks things up before answering:

  - "depend..."     -> fetch_edges(edge_type="depends_on")
  - "health/status" -> health_check()
  - anything else   -> fetch_applications()

and, once the tool result is back, answers from that result, so a test can
check the reply carries data that could only have come from the connectors.
"""
from __future__ import annotations

import json

from src.chat.llm.base import LLMProvider, ToolCall, Turn


def _last_user_message(messages: list[dict]) -> str:
    return next((str(m["content"]) for m in reversed(messages) if m["role"] == "user"), "")


def _pick_tool(question: str) -> tuple[str, dict]:
    q = question.lower()
    if "depend" in q:
        return "fetch_edges", {"edge_type": "depends_on"}
    if "health" in q or "status" in q:
        return "health_check", {}
    return "fetch_applications", {}


def _answer_from(name: str, content: str, is_error: bool) -> str:
    if is_error:
        return f"I could not reach the connectors ({name} failed): {content[:200]}"
    try:
        data = json.loads(content)
    except ValueError:
        return f"{name} returned something I could not read."
    if name == "fetch_applications":
        apps = data.get("applications", [])
        names = ", ".join(sorted(a["name"] for a in apps))
        return f"You have {len(apps)} applications: {names}."
    if name == "fetch_edges":
        return f"There are {len(data.get('edges', []))} dependencies between applications."
    if name == "health_check":
        return "Connector health: " + json.dumps(data, sort_keys=True)
    return f"{name}: {content[:200]}"


class ScriptedToolProvider(LLMProvider):
    supports_tools = True

    def __init__(self, **_: object) -> None:
        pass

    def complete(self, messages: list[dict], max_tokens: int) -> str:
        # Used for running summaries, and when no tools are offered.
        return f"(scripted) {_last_user_message(messages)[:200]}"

    def complete_turn(self, messages: list[dict], max_tokens: int, tools: list[dict]) -> Turn:
        last = messages[-1] if messages else {}
        if last.get("role") == "tool":
            return Turn(text=_answer_from(last["name"], last["content"], bool(last.get("is_error"))))

        name, args = _pick_tool(_last_user_message(messages))
        if name not in {t["name"] for t in tools}:
            return Turn(text=f"(scripted) {name} is not available to me.")
        return Turn(tool_calls=[ToolCall(id="call_1", name=name, arguments=args)])
