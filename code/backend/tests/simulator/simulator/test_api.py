
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from src.simulator.api import app

client = TestClient(app)


def load_demo_topology():
    path = (
        Path(__file__).resolve().parents[4]
        / "quantumready-os"
        / "examples"
        / "example_topology.yaml"
    )

    with open(path, encoding="utf-8") as file:
        return yaml.safe_load(file)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_scenarios():
    response = client.get("/api/simulations/scenarios")
    assert response.status_code == 200
    assert "pqc-hardening" in response.json()["scenarios"]


def test_demo_simulation():
    response = client.post("/api/simulations/demo")
    assert response.status_code == 200

    result = response.json()

    assert result["scenario"] == "pqc-hardening"
    assert result["node_id"] == "edge-gw-01"
    assert result["proposed_score"] > result["current_score"]
    assert result["proposed_failing_findings"] < result["current_failing_findings"]
    assert "current_pillars" in result
    assert "proposed_pillars" in result


def test_invalid_scenario():
    response = client.post(
        "/api/simulations",
        json={
            "scenario": "unknown-scenario",
            "node_id": "edge-gw-01",
            "topology": load_demo_topology(),
        },
    )

    assert response.status_code == 400
