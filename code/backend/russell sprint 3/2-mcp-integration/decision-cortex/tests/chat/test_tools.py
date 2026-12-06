"""The assistant calling the MCP connector server's tools."""
import json

import httpx
import pytest

from src.chat import config
from src.chat.llm import LLMProvider, Reply, ToolCall, Turn
from src.chat.llm.anthropic import AnthropicProvider
from src.chat.llm.echo import EchoProvider
from src.chat.llm.openai_compat import OpenAICompatibleProvider
from src.chat.sessions import SessionService
from src.chat.storage import get_store
from src.chat.tools import McpToolBox, ToolBox, get_toolbox
from src.connectors.tools import mcp

READ_ONLY = {"fetch_nodes", "fetch_applications", "fetch_edges", "health_check"}


@pytest.fixture
def toolbox():
    return McpToolBox(mcp, READ_ONLY, max_chars=100_000, timeout=30)


class StaticTools(ToolBox):
    def __init__(self):
        self.calls = []

    def specs(self):
        return [{"name": "lookup", "description": "Look something up", "input_schema": {"type": "object"}}]

    def call(self, name, arguments):
        self.calls.append((name, arguments))
        return json.dumps({"answer": 42}), False


class ScriptedLLM(LLMProvider):
    """Plays back a list of Turns and records what it was sent."""
    supports_tools = True

    def __init__(self, turns):
        self.turns = list(turns)
        self.seen = []

    def complete(self, messages, max_tokens):
        return self.complete_turn(messages, max_tokens, []).text

    def complete_turn(self, messages, max_tokens, tools):
        self.seen.append((list(messages), tools))
        return self.turns.pop(0)


# --- the MCP server's tools, in-process ---------------------------------------

def test_offers_the_mcp_servers_read_only_tools(toolbox):
    specs = {s["name"]: s for s in toolbox.specs()}
    assert set(specs) == READ_ONLY  # export_csv writes files, so it isn't offered
    assert specs["fetch_nodes"]["input_schema"]["properties"]["node_type"]
    assert "BlueDolphin" in specs["fetch_nodes"]["description"]


def test_calls_a_tool_and_returns_its_json(toolbox):
    text, is_error = toolbox.call("fetch_applications", {})
    data = json.loads(text)
    assert not is_error
    assert data["count"] == len(data["applications"]) > 0
    assert data["mode"] == {"bluedolphin": "sample", "leanix": "sample"}


def test_filters_pass_through(toolbox):
    text, _ = toolbox.call("fetch_nodes", {"node_type": "application"})
    nodes = json.loads(text)["nodes"]
    assert nodes and {n["node_type"] for n in nodes} == {"application"}


@pytest.mark.parametrize("name, args", [
    ("export_csv", {}),                   # exists on the server, not offered to the assistant
    ("no_such_tool", {}),
    ("fetch_nodes", {"node_type": 5}),    # fails the tool's own input validation
])
def test_bad_calls_come_back_as_errors_not_exceptions(toolbox, name, args):
    text, is_error = toolbox.call(name, args)
    assert is_error and text


def test_big_results_are_truncated():
    box = McpToolBox(mcp, READ_ONLY, max_chars=200, timeout=30)
    text, is_error = box.call("fetch_nodes", {})
    assert not is_error
    assert text.startswith("{") and "[truncated:" in text


def test_toolbox_selection(monkeypatch):
    monkeypatch.setattr(config, "TOOLS", "none")
    assert get_toolbox() is None
    monkeypatch.setattr(config, "TOOLS", "mcp")
    assert isinstance(get_toolbox(), McpToolBox)
    monkeypatch.setattr(config, "TOOLS", "nope")
    with pytest.raises(ValueError):
        get_toolbox()


# --- the tool loop ---------------------------------------------------------------

def test_respond_runs_tools_then_answers():
    tools = StaticTools()
    llm = ScriptedLLM([
        Turn("Let me check.", [ToolCall("c1", "lookup", {"q": "x"})]),
        Turn("The answer is 42."),
    ])
    reply = llm.respond([{"role": "user", "content": "?"}], 100, tools)
    assert reply == Reply("The answer is 42.", ["lookup"])
    assert tools.calls == [("lookup", {"q": "x"})]
    second_call_messages = llm.seen[1][0]
    assert second_call_messages[-1] == {
        "role": "tool", "tool_call_id": "c1", "name": "lookup", "content": '{"answer": 42}', "is_error": False,
    }


def test_respond_stops_a_runaway_tool_loop():
    looping = Turn("", [ToolCall("c", "lookup", {})])
    llm = ScriptedLLM([looping, looping, Turn("Best I can do.")])
    reply = llm.respond([{"role": "user", "content": "?"}], 100, StaticTools(), max_rounds=2)
    assert reply.text == "Best I can do."
    assert llm.seen[-1][1] == []  # the last call offers no tools, so it has to answer


def test_providers_without_tool_support_just_complete():
    reply = EchoProvider().respond([{"role": "user", "content": "hi"}], 100, StaticTools())
    assert reply.tools_used == [] and "hi" in reply.text


# --- adapters: tool calls on the wire ----------------------------------------------

def scripted_client(responses, seen):
    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=responses.pop(0))
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_anthropic_tool_use_round_trip():
    seen = []
    client = scripted_client([
        {"content": [
            {"type": "text", "text": "Checking."},
            {"type": "tool_use", "id": "tu_1", "name": "lookup", "input": {"q": "x"}},
        ]},
        {"content": [{"type": "text", "text": "It's 42."}]},
    ], seen)
    llm = AnthropicProvider("claude-x", client=client)
    reply = llm.respond([{"role": "system", "content": "sys"}, {"role": "user", "content": "?"}], 100, StaticTools())

    assert reply == Reply("It's 42.", ["lookup"])
    assert seen[0]["tools"] == [{"name": "lookup", "description": "Look something up", "input_schema": {"type": "object"}}]
    assert seen[0]["system"] == "sys"
    followup = seen[1]["messages"]
    assert followup[1] == {"role": "assistant", "content": [
        {"type": "text", "text": "Checking."},
        {"type": "tool_use", "id": "tu_1", "name": "lookup", "input": {"q": "x"}},
    ]}
    assert followup[2] == {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "tu_1", "content": '{"answer": 42}'},
    ]}


def test_openai_tool_call_round_trip():
    seen = []
    client = scripted_client([
        {"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "call_1", "type": "function", "function": {"name": "lookup", "arguments": '{"q": "x"}'}},
        ]}}]},
        {"choices": [{"message": {"content": "It's 42."}}]},
    ], seen)
    llm = OpenAICompatibleProvider("gpt-x", client=client)
    reply = llm.respond([{"role": "user", "content": "?"}], 100, StaticTools())

    assert reply == Reply("It's 42.", ["lookup"])
    assert seen[0]["tools"][0] == {"type": "function", "function": {
        "name": "lookup", "description": "Look something up", "parameters": {"type": "object"},
    }}
    followup = seen[1]["messages"]
    assert followup[1]["tool_calls"][0]["function"] == {"name": "lookup", "arguments": '{"q":"x"}'}
    assert followup[2] == {"role": "tool", "tool_call_id": "call_1", "content": '{"answer": 42}'}


def test_plain_completion_sends_no_tools():
    seen = []
    client = scripted_client([{"content": [{"type": "text", "text": "hi"}]}], seen)
    assert AnthropicProvider("claude-x", client=client).complete([{"role": "user", "content": "?"}], 10) == "hi"
    assert "tools" not in seen[0]


# --- end to end through a chat session, with the real MCP tools ---------------------

def test_chat_turn_uses_the_mcp_tools(tmp_path, toolbox):
    store = get_store(f"sqlite:///{tmp_path / 'chat.db'}")
    llm = ScriptedLLM([
        Turn("", [ToolCall("c1", "fetch_applications", {})]),
        Turn("You have 7 applications (sample data)."),
    ])
    service = SessionService(store, llm, toolbox)
    sid = service.create("usr_a")["id"]

    result = service.send("usr_a", sid, "How many applications do we have?")

    assert result["tools_used"] == ["fetch_applications"]
    assert result["assistant"]["content"] == "You have 7 applications (sample data)."
    system_prompt, offered = llm.seen[0][0][0]["content"], llm.seen[0][1]
    assert config.TOOLS_PROMPT in system_prompt
    assert {t["name"] for t in offered} == READ_ONLY
    tool_result = json.loads(llm.seen[1][0][-1]["content"])
    assert tool_result["count"] == 7
    # Only the conversation is stored, not the tool transcript.
    assert [m["role"] for m in service.history("usr_a", sid)] == ["user", "assistant"]
    store.close()


def test_no_tools_prompt_when_the_model_cant_use_tools(tmp_path, toolbox):
    store = get_store(f"sqlite:///{tmp_path / 'chat.db'}")
    service = SessionService(store, EchoProvider(), toolbox)
    assert service.tools is None
    sid = service.create("usr_a")["id"]
    assert service.send("usr_a", sid, "hi")["tools_used"] == []
    store.close()
