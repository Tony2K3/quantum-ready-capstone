"""Tools the assistant can call while answering.

The assistant's tools come from the MCP connector server (src/connectors/tools.py):
the same tool list, descriptions, input schemas and validation an MCP client
gets over stdio, called in-process so the chat backend doesn't have to run
and supervise a second process. The MCP server itself is unchanged and still
runs on its own with `python -m src.main mcp`.

CHAT_TOOLS picks the source ("mcp" or "none"), and CHAT_MCP_TOOLS which tools
the assistant may use. The default is the read-only ones; export_csv writes
files on the server and is left out.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import Coroutine
from typing import Any

from . import config

log = logging.getLogger(__name__)


class ToolBox:
    def specs(self) -> list[dict]:
        """[{"name", "description", "input_schema"}] for the tools on offer."""
        raise NotImplementedError

    def call(self, name: str, arguments: dict) -> tuple[str, bool]:
        """Run a tool. Returns (result text, is_error); never raises for a tool failure."""
        raise NotImplementedError


class McpToolBox(ToolBox):
    """The MCP connector server's tools, called in-process."""

    def __init__(self, server: Any, allowed: set[str], max_chars: int, timeout: float):
        self.server = server
        self.allowed = allowed
        self.max_chars = max_chars
        self.timeout = timeout
        # The connectors are async and keep state (caches, circuit breakers)
        # between calls, so they get one long-lived event loop of their own
        # rather than a fresh loop per request from FastAPI's worker threads.
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, name="mcp-tools", daemon=True).start()
        self._specs: list[dict] | None = None

    def _run(self, coro: Coroutine[Any, Any, Any]) -> Any:
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(self.timeout)

    def specs(self) -> list[dict]:
        if self._specs is None:
            tools = self._run(self.server.list_tools())
            self._specs = [
                {"name": t.name, "description": t.description or "", "input_schema": t.inputSchema}
                for t in tools if t.name in self.allowed
            ]
            missing = self.allowed - {s["name"] for s in self._specs}
            if missing:
                log.warning("CHAT_MCP_TOOLS names tools the MCP server doesn't have: %s", sorted(missing))
        return self._specs

    def call(self, name: str, arguments: dict) -> tuple[str, bool]:
        if name not in {s["name"] for s in self.specs()}:
            return f"Tool {name!r} is not available.", True
        try:
            result = self._run(self.server.call_tool(name, arguments or {}))
        except TimeoutError:
            log.warning("MCP tool %s timed out after %ss", name, self.timeout)
            return f"Tool {name} timed out.", True
        except Exception as e:  # noqa: BLE001 - a tool failure is told to the model, not a failed chat turn
            log.warning("MCP tool %s failed: %s", name, e)
            return f"Tool {name} failed: {e}", True
        return self._truncate(_result_text(result)), False

    def _truncate(self, text: str) -> str:
        if len(text) <= self.max_chars:
            return text
        return text[: self.max_chars] + f"\n[truncated: {len(text) - self.max_chars} more characters. Narrow the query, e.g. with a type filter.]"


def _result_text(result: Any) -> str:
    """FastMCP returns content blocks, or (content blocks, structured output)."""
    if isinstance(result, tuple):
        content, structured = result
        if structured is not None:
            return json.dumps(structured, default=str)
        result = content
    if isinstance(result, dict):
        return json.dumps(result, default=str)
    parts = [getattr(block, "text", None) for block in result or []]
    return "\n".join(p for p in parts if p)


def get_toolbox() -> ToolBox | None:
    if config.TOOLS == "none":
        return None
    if config.TOOLS == "mcp":
        from src.connectors.tools import mcp

        return McpToolBox(mcp, set(config.MCP_TOOLS), config.TOOL_RESULT_MAX_CHARS, config.TOOL_TIMEOUT_SECONDS)
    raise ValueError(f"Unknown CHAT_TOOLS {config.TOOLS!r}; choose 'mcp' or 'none'")
