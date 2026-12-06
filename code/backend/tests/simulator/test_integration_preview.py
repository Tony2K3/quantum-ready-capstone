
from fastapi.testclient import TestClient
from qros.models import Topology
from qros.scoring import assess

from src.simulator.api import app, get_rubric

client = TestClient(app)

URL = "/api/simulations/integration-preview"


def make_payload():
    return {
        "baseline_score": 80,
        "existing_node_ids": ["edge-gw-01"],
        "node_id": "vendor-01",
        "integration": {
            "name": "PQC Vendor A",
            "integration_type": "API Service",
            "connected_to": ["edge-gw-01"],
            "pqc_supported": True,
            "encryption": "ML-KEM-768",
            "tls_version": "1.3",
            "crypto_agility": True,
            "migration_plan": True,
        },
        "node_details": {},
    }


def test_missing_vendor_details():
    response = client.post(URL, json=make_payload())

    assert response.status_code == 200
    data = response.json()

    assert data["node_validation_status"] == "insufficient_data"
    assert data["estimated_score"] is None
    assert data["score_status"] == "not_calculated"


def test_invalid_dependency():
    payload = make_payload()
    payload["integration"]["connected_to"] = ["unknown-node"]

    response = client.post(URL, json=payload)

    assert response.status_code == 400
    assert "Unknown connected node IDs" in response.json()["detail"]


def test_missing_required_integration_name():
    payload = make_payload()
    payload["integration"]["name"] = ""

    response = client.post(URL, json=payload)

    assert response.status_code == 422


def test_missing_baseline_context():
    response = client.post(URL, json=make_payload())

    assert response.status_code == 200
    assert response.json()["estimated_score"] is None


def test_duplicate_node_id():
    payload = make_payload()
    payload["node_id"] = "edge-gw-01"

    response = client.post(URL, json=payload)

    # This currently may fail because duplicate validation
    # only executes after node conversion succeeds.
    assert response.status_code == 400


def make_scoring_payload(pqc=True):
    payload = make_payload()

    payload["node_details"] = {
        "type": "cloud",
        "os": {
            "family": "linux",
            "eol_date": "2030-12-31",
        },
        "compute": {
            "crypto_libraries": [{
                "name": "OpenSSL",
                "version": "3.5",
                "pqc_capable": pqc,
            }],
        },
        "network": {
            "exposure": "public",
            "protocols": [{
                "name": "tls",
                "version": "1.3",
                "key_exchange": (
                    ["ML-KEM-768"] if pqc else ["ECDHE"]
                ),
            }],
        },
        "security": {
            "key_management": {
                "type": "kms",
                "rotation_policy_days": 90,
            },
            "crypto_agility": pqc,
            "certificates": [{
                "signature_algorithm": "ML-DSA-65",
            }],
        },
        "governance": {
            "owner": "Security Team",
            "inventory_status": "complete",
            "pqc_migration_plan": pqc,
            "data_classification": "internal",
        },
    }

    # Generate a baseline using the real QROS engine.
    existing_node = {
        **payload["node_details"],
        "id": "edge-gw-01",
        "name": "Existing Gateway",
    }

    baseline_assessment = assess(
        Topology(
            organization="test",
            nodes=[existing_node],
        ),
        get_rubric(),
    )

    payload["baseline_score"] = (
        baseline_assessment.composite_score
    )

    payload["baseline"] = {
        "node_count": 1,
        "pillar_scores": {
            name: result.score
            for name, result in baseline_assessment.pillars.items()
        },
        "critical_failure_present": any(
            finding.status == "fail"
            and finding.severity == "critical"
            for finding in baseline_assessment.findings
        ),
    }

    return payload


def test_unified_api_calculates_score():
    response = client.post(
        URL,
        json=make_scoring_payload(pqc=True),
    )

    assert response.status_code == 200

    data = response.json()

    assert data["score_status"] == "calculated"
    assert data["estimated_score"] is not None
    assert data["score_delta"] is not None
    assert data["node_validation_status"] == "ready"



def test_unified_api_applies_critical_cap():
    # Start with a PQC-capable existing gateway.
    payload = make_scoring_payload(pqc=True)

    # Proposed vendor does not support PQC.
    payload["integration"]["pqc_supported"] = False
    payload["integration"]["encryption"] = "ECDHE"

    payload["integration"]["crypto_agility"] = False
    payload["integration"]["migration_plan"] = False

    payload["node_details"]["compute"]["crypto_libraries"][0][
        "pqc_capable"
    ] = False

    payload["node_details"]["network"]["protocols"][0][
        "key_exchange"
    ] = ["ECDHE"]

    payload["node_details"]["security"]["crypto_agility"] = False
    payload["node_details"]["governance"]["pqc_migration_plan"] = False

    response = client.post(URL, json=payload)

    assert response.status_code == 200

    data = response.json()
    cap = get_rubric().aggregation.critical_cap

    assert payload["baseline"]["critical_failure_present"] is False
    assert data["score_status"] == "calculated"
    assert data["critical_cap_applied"] is True
    assert data["estimated_score"] <= cap

    assert any(
        finding["check_id"] == "NET-003"
        for finding in data["qros_findings"]
    )


def test_conflicting_crypto_agility_rejected():
    payload = make_scoring_payload(pqc=True)

    payload["integration"]["crypto_agility"] = True
    payload["node_details"]["security"]["crypto_agility"] = False

    response = client.post(URL, json=payload)

    assert response.status_code == 400
    assert "Conflicting crypto_agility" in response.json()["detail"]


def test_conflicting_migration_plan_rejected():
    payload = make_scoring_payload(pqc=True)

    payload["integration"]["migration_plan"] = True
    payload["node_details"]["governance"]["pqc_migration_plan"] = False

    response = client.post(URL, json=payload)

    assert response.status_code == 400
    assert "Conflicting migration_plan" in response.json()["detail"]


def test_baseline_score_mismatch():
    payload = make_scoring_payload(pqc=True)
    payload["baseline_score"] = 75

    response = client.post(URL, json=payload)

    assert response.status_code == 400
    assert "baseline_score does not match" in response.json()["detail"]


def test_baseline_node_count_mismatch():
    payload = make_scoring_payload(pqc=True)
    payload["baseline"]["node_count"] = 5

    response = client.post(URL, json=payload)

    assert response.status_code == 400
    assert "node_count does not match" in response.json()["detail"]


def test_baseline_pillar_mismatch():
    payload = make_scoring_payload(pqc=True)
    payload["baseline"]["pillar_scores"].pop("network")

    response = client.post(URL, json=payload)

    assert response.status_code == 400
    assert "pillar names do not match" in response.json()["detail"]


def test_valid_baseline_accepted():
    payload = make_scoring_payload(pqc=True)

    response = client.post(URL, json=payload)

    assert response.status_code == 200
    assert response.json()["score_status"] == "calculated"
