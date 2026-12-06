from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.analysis import JevError
from src.simulator.api import app

client = TestClient(app)

ENDPOINT = "/api/simulations/jev/integration-preview"


@pytest.fixture
def payload():
    return {
        "architecture": {
            "applications": [
                {
                    "id": "APP-001",
                    "name": "Existing Application",
                    "pqc_readiness": "Ready",
                    "crypto_agility": True,
                }
            ],
            "connections": [],
        },
        "proposed_application": {
            "id": "APP-002",
            "name": "Legacy Application",
            "pqc_readiness": "Not Ready",
            "crypto_agility": False,
            "cryptographic_dependencies": ["RSA-2048"],
        },
    }


def make_priority(app_id, name, score, level, vulnerability=0.1):
    return {
        "application_id": app_id,
        "application_name": name,
        "priority_score": score,
        "priority_level": level,
        "dimension_scores": {
            "quantum_vulnerability": vulnerability,
        },
        "key_factors": [],
        "critical_check_failures": [],
        "missing_fields": [],
    }


@patch("src.simulator.api.run_jev_integration_preview")
@patch("src.simulator.api.JevClient.from_env")
def test_jev_preview_success(
    mock_client, mock_preview, payload
):
    existing = make_priority(
        "APP-001", "Existing Application", 20, "Low"
    )

    proposed = make_priority(
        "APP-002", "Legacy Application", 80, "High",
        vulnerability=0.9,
    )

    mock_preview.return_value = {
        "baseline_priorities": [existing],
        "simulated_priorities": [proposed, existing],
        "proposed_application_priority": proposed,
        "baseline_priority_score": 20,
        "simulated_priority_score": 50,
        "priority_score_delta": 30,
        "baseline_readiness_score": 90,
        "simulated_readiness_score": 50,
        "readiness_score_delta": -40,
        "proposed_application_readiness": 10,
    }

    response = client.post(ENDPOINT, json=payload)

    assert response.status_code == 200

    result = response.json()

    assert result["baseline_priority_score"] == 20
    assert result["simulated_priority_score"] == 50
    assert result["priority_score_delta"] == 30
    assert result["baseline_readiness_score"] == 90
    assert result["simulated_readiness_score"] == 50
    assert result["readiness_score_delta"] == -40
    assert result["proposed_application_readiness"] == 10

    assert result["proposed_application_priority"][
        "dimension_scores"
    ]["quantum_vulnerability"] == pytest.approx(0.9)
    

    mock_client.assert_called_once()
    mock_preview.assert_called_once()


@patch("src.simulator.api.JevClient.from_env")
def test_jev_duplicate_application(mock_client, payload):
    payload["proposed_application"]["id"] = "APP-001"

    response = client.post(ENDPOINT, json=payload)

    assert response.status_code == 422
    mock_client.assert_not_called()


@patch("src.simulator.api.JevClient.from_env")
def test_jev_missing_application(mock_client, payload):
    del payload["proposed_application"]

    response = client.post(ENDPOINT, json=payload)

    assert response.status_code == 422
    mock_client.assert_not_called()


@patch("src.simulator.api.JevClient.from_env")
def test_jev_configuration_error(mock_client, payload):
    mock_client.side_effect = JevError(
        "Missing configuration"
    )

    response = client.post(ENDPOINT, json=payload)

    assert response.status_code == 503
    assert (
        response.json()["detail"]
        == "JEV service is not configured"
    )


@patch("src.simulator.api.run_jev_integration_preview")
@patch("src.simulator.api.JevClient.from_env")
def test_jev_service_failure(
    mock_client, mock_preview, payload
):
    mock_preview.side_effect = JevError(
        "Upstream service failed"
    )

    response = client.post(ENDPOINT, json=payload)

    assert response.status_code == 502
    assert (
        response.json()["detail"]
        == "JEV scoring service failed"
    )


@patch("src.simulator.api.run_jev_integration_preview")
@patch("src.simulator.api.JevClient.from_env")
def test_jev_invalid_simulation(
    mock_client, mock_preview, payload
):
    mock_preview.side_effect = ValueError(
        "Invalid architecture"
    )

    response = client.post(ENDPOINT, json=payload)

    assert response.status_code == 400