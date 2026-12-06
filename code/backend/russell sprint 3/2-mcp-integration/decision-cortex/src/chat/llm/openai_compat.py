"""Adapter for any OpenAI-compatible /chat/completions endpoint (text and tool use).

Covers OpenAI, Azure OpenAI (via base_url), Ollama, vLLM, LM Studio, llama.cpp
server, Groq, Together, Mistral, DeepSeek, OpenRouter, Gemini's OpenAI-compatible
endpoint, etc. — just point base_url at the service. Tool use needs a model and
server that support OpenAI-style function calling.
"""
import json

import httpx

from .base import LLMError, LLMProvider, ToolCall, Turn, arguments_json


class OpenAICompatibleProvider(LLMProvider):
    supports_tools = True

    def __init__(self, model: str, base_url: str = "", api_key: str = "",
                 timeout: float = 60, client: httpx.Client | None = None):
        if not model:
            raise ValueError("CHAT_LLM_MODEL is required for the openai provider")
        self.model = model
        self.url = (base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.client = client or httpx.Client(timeout=timeout, headers=headers)

    def complete(self, messages: list[dict], max_tokens: int) -> str:
        return self.complete_turn(messages, max_tokens, []).text

    def complete_turn(self, messages: list[dict], max_tokens: int, tools: list[dict]) -> Turn:
        payload: dict = {"model": self.model, "messages": _to_openai(messages), "max_tokens": max_tokens}
        if tools:
            payload["tools"] = [
                {"type": "function", "function": {
                    "name": t["name"], "description": t["description"], "parameters": t["input_schema"],
                }}
                for t in tools
            ]
        try:
            resp = self.client.post(self.url, json=payload)
            resp.raise_for_status()
            message = resp.json()["choices"][0]["message"]
            calls = []
            for c in message.get("tool_calls") or []:
                fn = c["function"]
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except ValueError:
                    args = {"_unparseable_arguments": fn.get("arguments")}
                calls.append(ToolCall(id=c["id"], name=fn["name"], arguments=args if isinstance(args, dict) else {}))
            return Turn(message.get("content") or "", calls)
        except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as e:
            raise LLMError(f"OpenAI-compatible request failed: {e}") from e


def _to_openai(messages: list[dict]) -> list[dict]:
    out = []
    for m in messages:
        if m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        elif m["role"] == "assistant" and m.get("tool_calls"):
            out.append({
                "role": "assistant",
                "content": m.get("content") or None,
                "tool_calls": [
                    {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": arguments_json(c.arguments)}}
                    for c in m["tool_calls"]
                ],
            })
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out
