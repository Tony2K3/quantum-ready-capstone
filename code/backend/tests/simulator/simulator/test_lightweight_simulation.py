
"""Tests for lightweight integration simulation."""

import sys
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from src.simulator.lightweight import (
    PreviewRequest,
    preview_integration,
)


def test_safe_integration_preliminary_pass():
    request = PreviewRequest(
        baseline_score=80,
        existing_node_ids=["gateway"],
        integration={
            "name": "Vendor A",
            "integration_type": "API",
            "connected_to": ["gateway"],
            "pqc_supported": True,
            "encryption": "ML-KEM-768",
            "tls_version": "1.3",
            "crypto_agility": True,
            "migration_plan": True,
        },
    )

    result = preview_integration(request)

    assert result["status"] == "preliminary_pass"
    assert result["estimated_score"] is None
    assert result["baseline_score"] == 80
    assert result["is_hypothetical"] is True


def test_missing_data_is_not_assumed_safe():
    request = PreviewRequest(
        baseline_score=80,
        integration={
            "name": "Unknown Vendor",
            "integration_type": "API",
        },
    )

    result = preview_integration(request)

    assert result["status"] == "needs_review"
    assert "pqc_supported" in result["missing_fields"]
    assert result["score_delta"] is None


def test_explicit_non_pqc_is_high_risk():
    request = PreviewRequest(
        baseline_score=80,
        integration={
            "name": "Legacy Vendor",
            "integration_type": "API",
            "pqc_supported": False,
        },
    )

    result = preview_integration(request)

    assert result["status"] == "high_risk"


def test_unknown_dependencies_rejected():
    request = PreviewRequest(
        baseline_score=80,
        existing_node_ids=["gateway"],
        integration={
            "name": "Vendor A",
            "integration_type": "API",
            "connected_to": ["missing-node"],
        },
    )

    try:
        preview_integration(request)
    except ValueError as exc:
        assert "Unknown connected node IDs" in str(exc)
    else:
        raise AssertionError(
            "Unknown dependency must be rejected"
        )
