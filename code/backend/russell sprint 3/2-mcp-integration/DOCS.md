# 2. MCP integration: the chat assistant calls the MCP connector tools

**Commit:** `0df7aaa` "Let the chat assistant call the MCP connector tools"
**Prerequisite:** the MCP connector server (`apps/decision-cortex/src/connectors/`,
your earlier "add mcp backend" commit `0b5f13c`, already in the repo). This
sprint only *connects* the chat to it.

## What it does

The assistant can now answer from real enterprise-architecture data instead of
guessing. Questions like "which applications do we have?" or "what depends on
the Payments Gateway?" make the model call the MCP connector tools, which pull
from BlueDolphin and LeanIX (or the built-in sample data offline).

The MCP server's main job is unchanged: feeding the roadmap generator and other
MCP clients. It still runs standalone with `python -m src.main mcp`.

```
user message
   v
LLMProvider.respond()  -- tool loop, up to CHAT_TOOL_MAX_ROUNDS --
   |  model asks for a tool              ^ tool result (or error) goes back to the model
   v                                     |
McpToolBox.call()  --in-process-->  FastMCP.call_tool()  -->  connectors (BlueDolphin + LeanIX)
   v
final answer  +  tools_used  -->  stored reply, shown in the UI as "Looked up ..."
```

## Files (final versions, repo path `apps/decision-cortex/`)

| File | What it does |
|---|---|
| `src/chat/tools.py` | **The bridge.** `McpToolBox` calls the MCP server **in-process** (`FastMCP.list_tools` / `call_tool`). The model gets exactly the tool list, descriptions, input schemas and validation an MCP client sees over stdio, without a second process |
| `src/chat/llm/base.py` | Provider-neutral tool loop in `LLMProvider.respond()`, plus the `ToolCall`, `Turn` and `Reply` types. Capped rounds, then a forced final answer |
| `src/chat/llm/anthropic.py` | Tool calling for the Anthropic Messages API (`tool_use` / `tool_result` blocks) |
| `src/chat/llm/openai_compat.py` | Tool calling for any OpenAI-compatible API (`tool_calls`): OpenAI, Azure, Ollama, vLLM, Groq, Gemini's OpenAI endpoint, and others |
| `src/chat/llm/__init__.py` | Exports the new types |
| `src/chat/sessions.py` | The chat turn uses the tool loop and returns `tools_used` |
| `src/chat/app.py` | Passes the toolbox into the service |
| `tests/chat/test_tools.py` | Unit tests (below) |
| `patches/` | The commit exactly as made |

The commit also added the tool settings to `config.py` (final version in
1-chat-auth-hardening) and the "Looked up ..." line in the web UI (3-chat-frontend-integration).

## Design decisions

- **Read-only by default.** Only `fetch_nodes`, `fetch_applications`,
  `fetch_edges` and `health_check` are offered. `export_csv` writes files on
  the server, so the model never gets it.
- **One long-lived event loop for the connectors.** Their caches and circuit
  breakers then behave exactly as in the MCP server, rather than resetting
  every request.
- **Failures don't fail the turn.** A tool error, timeout or bad argument goes
  back to the model as an error result, and it answers with what it has.
- **Large results are truncated** to `CHAT_TOOL_RESULT_MAX_CHARS`, so one big
  lookup can't overflow the context window.
- **No tool support, no change.** Providers without tool support (`echo`,
  custom adapters without `supports_tools`) work exactly as before, and no
  tools are offered.
- **Only the conversation is stored**, not the tool transcript. The API
  returns `tools_used` so the UI can show which data was used.
- **Known limitation:** connector data is not scoped per organization. Every
  user with `ai:invoke` sees the one BlueDolphin/LeanIX workspace the server
  is configured for. That's fine for one customer per deployment; multi-tenant
  use needs per-org connector credentials first.

## Config (env vars)

| Variable | Default | Meaning |
|---|---|---|
| `CHAT_TOOLS` | `mcp` | `mcp` or `none` |
| `CHAT_MCP_TOOLS` | the 4 read-only tools | Comma-separated allowlist |
| `CHAT_TOOL_MAX_ROUNDS` | 5 | Tool-call rounds per reply before forcing an answer |
| `CHAT_TOOL_RESULT_MAX_CHARS` | 12000 | Truncation limit per tool result |
| `CHAT_TOOL_TIMEOUT_SECONDS` | 30 | Per tool call |

## Tests (`tests/chat/test_tools.py`)

- Offers exactly the read-only tools, with their real schemas.
- Calls a tool and gets its JSON, and filters pass through.
- Bad calls (unknown tool, bad args, `export_csv`) come back as errors, not
  exceptions.
- Big results are truncated.
- The loop runs tools then answers. A runaway loop is stopped and forced to
  answer. Providers without tools just complete.
- Anthropic and OpenAI tool-call round trips, translated correctly.
- A real chat turn uses the MCP tools and stores the reply.

Also covered end to end in 4-e2e-testing: `test_chat_process.py` (through a
running server) and the cross-service suite (through the full stack, with
`tools_used == ["fetch_applications"]`).
