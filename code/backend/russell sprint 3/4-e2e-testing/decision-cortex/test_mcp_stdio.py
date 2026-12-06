"""The MCP connector server end to end, the way an MCP client sees it.

The unit tests call the connector code in-process. These start the real
server as a subprocess (`python -m src.main mcp`) and talk to it over stdio
with the MCP client SDK, so they also cover the entry point, the transport,
tool registration and JSON serialization. They also pin the contract the
roadmap generator depends on: `fetch_applications` must return Peter's
Application schema, in order.

No credentials or network: the subprocess runs on the built-in sample data.
"""
from __future__ import annotations

import csv
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from src.connectors.export import build_csv_tables
from src.connectors.schema import APPLICATION_FIELDS

ROOT = Path(__file__).resolve().parents[2]
LIVE_CREDENTIALS = ("BLUEDOLPHIN_API_KEY", "BLUEDOLPHIN_TENANT", "LEANIX_API_TOKEN", "LEANIX_HOST")
ALL_TOOLS = {"fetch_nodes", "fetch_applications", "fetch_edges", "health_check", "export_csv"}


@asynccontextmanager
async def mcp_session():
    # Strip live credentials so the subprocess always runs on sample data.
    env = {k: v for k, v in os.environ.items() if k not in LIVE_CREDENTIALS}
    params = StdioServerParameters(command=sys.executable, args=["-m", "src.main", "mcp"], cwd=str(ROOT), env=env)
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        yield session


def read_csv(path: Path) -> list[list[str]]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


async def call(session: ClientSession, name: str, args: dict | None = None):
    result = await session.call_tool(name, args or {})
    assert not result.isError, result.content
    if result.structuredContent is not None:
        data = result.structuredContent
        # FastMCP wraps non-object results as {"result": ...}.
        return data["result"] if set(data) == {"result"} else data
    return json.loads(result.content[0].text)  # type: ignore[union-attr]


async def test_lists_every_connector_tool_with_a_schema():
    async with mcp_session() as session:
        tools = {t.name: t for t in (await session.list_tools()).tools}
    assert set(tools) == ALL_TOOLS
    for tool in tools.values():
        assert tool.description, f"{tool.name} has no description for the model"
        assert tool.inputSchema.get("type") == "object"
    assert "node_type" in tools["fetch_nodes"].inputSchema["properties"]
    assert "edge_type" in tools["fetch_edges"].inputSchema["properties"]


async def test_fetch_applications_matches_the_roadmap_generators_schema():
    async with mcp_session() as session:
        data = await call(session, "fetch_applications")

    assert data["count"] == len(data["applications"]) > 0
    for app in data["applications"]:
        assert tuple(app) == APPLICATION_FIELDS, "field set or order drifted from Peter's schema"
        assert app["id"] and app["name"]
        # Crypto fields are off by default (see README), so they must be empty.
        for field in ("cryptography", "pqc_readiness", "crypto_agility", "key_management_type"):
            assert not app[field], f"{field} leaked while INCLUDE_CRYPTO_FIELDS is off"

    assert data["is_partial"] is False
    assert set(data["sources_ok"]) == {"bluedolphin", "leanix"}
    assert not data["sources_failed"]
    assert set(data["mode"].values()) == {"sample"}


async def test_nodes_and_edges_form_a_consistent_graph():
    async with mcp_session() as session:
        nodes = (await call(session, "fetch_nodes"))["nodes"]
        apps = (await call(session, "fetch_nodes", {"node_type": "application"}))["nodes"]
        deps = (await call(session, "fetch_edges", {"edge_type": "depends_on"}))["edges"]
        every_edge = (await call(session, "fetch_edges"))["edges"]

    ids = {n["id"] for n in nodes}
    assert apps and all(n["node_type"] == "application" for n in apps)
    assert {n["id"] for n in apps} <= ids
    assert deps and all(e["edge_type"] == "depends_on" for e in deps)
    # Every edge must point at nodes that exist, or the roadmap's ordering is wrong.
    dangling = [e for e in every_edge if e["from_node_id"] not in ids or e["to_node_id"] not in ids]
    assert dangling == []


async def test_filters_that_match_nothing_return_empty_not_errors():
    async with mcp_session() as session:
        nodes = await call(session, "fetch_nodes", {"node_type": "no_such_type"})
        edges = await call(session, "fetch_edges", {"edge_type": "no_such_type"})
    assert nodes["count"] == 0 and nodes["nodes"] == []
    assert edges["count"] == 0 and edges["edges"] == []


async def test_health_check_reports_both_sources():
    async with mcp_session() as session:
        statuses = await call(session, "health_check")
    assert {s["source"] for s in statuses} == {"bluedolphin", "leanix"}


async def test_bad_arguments_are_a_tool_error_not_a_crash():
    async with mcp_session() as session:
        result = await session.call_tool("fetch_nodes", {"node_type": 123})
        assert result.isError
        # The server is still answering after the bad call.
        assert (await call(session, "fetch_applications"))["count"] > 0


async def test_export_csv_writes_every_table(tmp_path):
    async with mcp_session() as session:
        data = await call(session, "export_csv", {"output_dir": str(tmp_path)})

    assert data["ok"] is True
    expected = {
        "applications.csv", "dependencies.csv", "data_objects.csv", "interfaces.csv",
        "it_components.csv", "business_capabilities.csv", "relationships.csv",
    }
    assert set(data["files"]) == expected
    for name, info in data["files"].items():
        rows = read_csv(tmp_path / name)
        assert len(rows) - 1 == info["rows"], f"{name}: row count does not match what the tool reported"

    header = read_csv(tmp_path / "applications.csv")[0]
    assert tuple(header[: len(APPLICATION_FIELDS)]) == APPLICATION_FIELDS


def test_checked_in_example_output_matches_the_sample_data():
    """example_output/ is the documented shape; it must not drift from the code."""
    tables = build_csv_tables(*_sample_topology())
    for name, (columns, rows) in tables.items():
        path = ROOT / "example_output" / name
        if not path.exists():
            pytest.fail(f"example_output/{name} is missing; regenerate it with export_csv")
        assert read_csv(path)[0] == list(columns), f"example_output/{name} header drifted from the code"


def _sample_topology():
    import asyncio

    from src.connectors.topology import all_topology

    topo = asyncio.run(all_topology())
    return topo["nodes"], topo["edges"]
