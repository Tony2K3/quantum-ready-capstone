"""Adapter for Anthropic's Messages API (text and tool use)."""
import httpx

from .base import LLMError, LLMProvider, ToolCall, Turn


class AnthropicProvider(LLMProvider):
    supports_tools = True

    def __init__(self, model: str, base_url: str = "", api_key: str = "",
                 timeout: float = 60, client: httpx.Client | None = None):
        if not model:
            raise ValueError("CHAT_LLM_MODEL is required for the anthropic provider")
        self.model = model
        self.url = (base_url or "https://api.anthropic.com").rstrip("/") + "/v1/messages"
        headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
        self.client = client or httpx.Client(timeout=timeout, headers=headers)

    def complete(self, messages: list[dict], max_tokens: int) -> str:
        return self.complete_turn(messages, max_tokens, []).text

    def complete_turn(self, messages: list[dict], max_tokens: int, tools: list[dict]) -> Turn:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        turns = _to_anthropic([m for m in messages if m["role"] != "system"])
        # The API requires the conversation to start with a user turn; context
        # trimming can leave an assistant message first.
        while turns and turns[0]["role"] != "user":
            turns.pop(0)

        payload: dict = {"model": self.model, "max_tokens": max_tokens, "messages": turns}
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = [
                {"name": t["name"], "description": t["description"], "input_schema": t["input_schema"]}
                for t in tools
            ]
        try:
            resp = self.client.post(self.url, json=payload)
            resp.raise_for_status()
            blocks = resp.json()["content"]
            text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
            calls = [
                ToolCall(id=b["id"], name=b["name"], arguments=b.get("input") or {})
                for b in blocks if b.get("type") == "tool_use"
            ]
            return Turn(text, calls)
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as e:
            raise LLMError(f"Anthropic request failed: {e}") from e


def _to_anthropic(messages: list[dict]) -> list[dict]:
    """Neutral messages -> Anthropic turns. Tool results ride in a user turn."""
    out: list[dict] = []
    for m in messages:
        if m["role"] == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if m.get("is_error"):
                block["is_error"] = True
            # Results for one assistant turn go together in a single user turn.
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        elif m["role"] == "assistant" and m.get("tool_calls"):
            content: list[dict] = [{"type": "text", "text": m["content"]}] if m.get("content") else []
            content += [
                {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                for c in m["tool_calls"]
            ]
            out.append({"role": "assistant", "content": content})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out
