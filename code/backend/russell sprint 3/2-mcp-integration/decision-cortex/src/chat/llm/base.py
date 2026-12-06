"""The contract every LLM adapter implements."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..context import estimate_tokens

if TYPE_CHECKING:
    from ..tools import ToolBox

log = logging.getLogger(__name__)


class LLMError(Exception):
    """Raised when a provider call fails (network, auth, bad response)."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class Turn:
    """One model response: some text, and possibly tools it wants run."""
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


@dataclass
class Reply:
    """The final answer to a user message, after any tool calls."""
    text: str
    tools_used: list[str] = field(default_factory=list)


class LLMProvider:
    """Subclass this to connect a new model.

    `messages` is provider-neutral: [{"role": "system"|"user"|"assistant",
    "content": str}], system first. Adapters translate it to their API's format.

    Tool use (optional): set `supports_tools = True` and implement
    `complete_turn`. During a tool loop the neutral list also carries
      {"role": "assistant", "content": str, "tool_calls": [ToolCall, ...]}
      {"role": "tool", "tool_call_id": str, "name": str, "content": str, "is_error": bool}
    which the adapter translates too. `respond` runs the loop; adapters don't.
    """

    supports_tools = False

    def __init__(self, model: str = "", base_url: str = "", api_key: str = "",
                 timeout: float = 60) -> None:
        """get_provider() passes these from config; adapters take what they need."""

    def complete(self, messages: list[dict], max_tokens: int) -> str:
        raise NotImplementedError

    def complete_turn(self, messages: list[dict], max_tokens: int, tools: list[dict]) -> Turn:
        """One call with tools offered. `tools` are {"name", "description", "input_schema"}."""
        raise NotImplementedError

    def respond(self, messages: list[dict], max_tokens: int,
                tools: ToolBox | None = None, max_rounds: int = 5) -> Reply:
        """Answer the conversation, letting the model call tools along the way."""
        specs = tools.specs() if tools else []
        if not specs or not self.supports_tools:
            return Reply(self.complete(messages, max_tokens))

        assert tools is not None
        convo = list(messages)
        used: list[str] = []
        for _ in range(max_rounds):
            turn = self.complete_turn(convo, max_tokens, specs)
            if not turn.tool_calls:
                return Reply(turn.text, used)
            convo.append({"role": "assistant", "content": turn.text, "tool_calls": turn.tool_calls})
            for call in turn.tool_calls:
                used.append(call.name)
                result, is_error = tools.call(call.name, call.arguments)
                convo.append({
                    "role": "tool", "tool_call_id": call.id, "name": call.name,
                    "content": result, "is_error": is_error,
                })

        # Still asking for tools after max_rounds: make it answer with what it has.
        log.warning("Tool loop hit %s rounds; asking for a final answer without tools", max_rounds)
        convo.append({"role": "user", "content": "Answer now using the information gathered so far."})
        return Reply(self.complete_turn(convo, max_tokens, []).text, used)

    def count_tokens(self, text: str) -> int:
        # Override with the model's real tokenizer when one is available.
        return estimate_tokens(text)


def arguments_json(arguments: dict) -> str:
    return json.dumps(arguments, separators=(",", ":"))
