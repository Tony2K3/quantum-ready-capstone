
from datetime import date, timedelta
from pathlib import Path

import pytest
from qros.models import Node, Topology
from qros.rubric import load_rubric
from qros.scoring import assess

from src.simulator.incremental_scoring import (
    BaselineContext,
    calculate_incremental_score,
)

RUBRIC_PATH = (
    Path(__file__).resolve().parents[4]
    / "quantumready-os"
    / "qros"
    / "rubric_data"
    / "rubric_v1.yaml"
)


def make_node(node_id: str, pqc: bool = True) -> Node:
    return Node.model_validate({
        "id": node_id,
        "name": node_id,
        "type": "cloud",
        "os": {
            "family": "linux",
            "eol_date": (
                date.today() + timedelta(days=730)
            ).isoformat(),
        },
        "compute": {
            "crypto_libraries": [{
                "name": "openssl",
                "version": "3.5",
                "pqc_capable": pqc,
            }]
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
    })


@pytest.fixture
def rubric():
    return load_rubric(RUBRIC_PATH)


@pytest.mark.parametrize("pqc", [True, False])
def test_incremental_matches_full_assessment(rubric, pqc):
    original_nodes = [
        make_node("node-1"),
        make_node("node-2"),
    ]
    proposed_node = make_node("new-vendor", pqc=pqc)

    original = assess(
        Topology(
            organization="test",
            nodes=original_nodes,
        ),
        rubric,
    )

    full = assess(
        Topology(
            organization="test",
            nodes=original_nodes + [proposed_node],
        ),
        rubric,
    )

    baseline = BaselineContext(
        node_count=len(original_nodes),
        pillar_scores={
            name: result.score
            for name, result in original.pillars.items()
        },
        critical_failure_present=any(
            finding.status == "fail"
            and finding.severity == "critical"
            for finding in original.findings
        ),
    )

    incremental = calculate_incremental_score(
        baseline,
        proposed_node,
        rubric,
    )

    assert incremental["estimated_score"] == pytest.approx(
        full.composite_score,
        abs=0.1,
    )

    assert incremental["score_delta"] == pytest.approx(
        round(
            full.composite_score - original.composite_score,
            1,
        ),
        abs=0.1,
    )


def test_invalid_baseline_pillar_scores(rubric):
    baseline = BaselineContext(
        node_count=2,
        pillar_scores={"security": 80},
        critical_failure_present=False,
    )

    with pytest.raises(ValueError):
        calculate_incremental_score(
            baseline,
            make_node("vendor"),
            rubric,
        )


def test_invalid_baseline_node_count():
    with pytest.raises(ValueError):
        BaselineContext(
            node_count=0,
            pillar_scores={},
            critical_failure_present=False,
        )
