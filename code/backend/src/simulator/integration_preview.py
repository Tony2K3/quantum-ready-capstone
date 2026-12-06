
"""Unified lightweight integration preview workflow."""

from __future__ import annotations

from pydantic import BaseModel, Field
from qros.models import Node
from qros.rubric import Rubric

from .incremental_scoring import (
    BaselineContext,
    calculate_incremental_score,
)
from .lightweight import (
    IntegrationInput,
    PreviewRequest,
    preview_integration,
)
from .vendor_converter import (
    VendorNodeRequest,
    convert_vendor_to_node,
)


class IntegrationPreviewRequest(BaseModel):
    baseline_score: float = Field(ge=0, le=100)
    existing_node_ids: list[str] = Field(default_factory=list)
    integration: IntegrationInput
    node_id: str = Field(min_length=1)
    node_details: dict = Field(default_factory=dict)
    baseline: BaselineContext | None = None


def validate_baseline_consistency(
    request: IntegrationPreviewRequest,
    rubric: Rubric,
) -> None:
    baseline = request.baseline

    if baseline is None:
        return

    if baseline.node_count != len(request.existing_node_ids):
        raise ValueError(
            "baseline.node_count does not match "
            "existing_node_ids count"
        )

    expected_pillars = set(rubric.pillars.keys())
    actual_pillars = set(baseline.pillar_scores.keys())

    if expected_pillars != actual_pillars:
        raise ValueError(
            "Baseline pillar names do not match QROS rubric"
        )

    weighted_score = sum(
        baseline.pillar_scores[name] * pillar.weight
        for name, pillar in rubric.pillars.items()
    )

    expected_score = weighted_score

    if baseline.critical_failure_present:
        expected_score = min(
            expected_score,
            rubric.aggregation.critical_cap,
        )

    if abs(round(expected_score, 1) - request.baseline_score) > 0.1:
        raise ValueError(
            "baseline_score does not match QROS baseline context"
        )


def run_integration_preview(
    request: IntegrationPreviewRequest,
    rubric: Rubric,
) -> dict:


    # Reject duplicate node IDs before any early return.
    if request.node_id in request.existing_node_ids:
        raise ValueError(
            f"Proposed node ID already exists: {request.node_id}"
        )

    validate_baseline_consistency(request, rubric)
    # Reject contradictory vendor security declarations.
    details = request.node_details

    security = details.get("security", {})
    governance = details.get("governance", {})

    if (
        request.integration.crypto_agility is not None
        and isinstance(security, dict)
        and "crypto_agility" in security
        and security["crypto_agility"]
        != request.integration.crypto_agility
    ):
        raise ValueError(
            "Conflicting crypto_agility values between "
            "integration and node_details"
        )

    if (
        request.integration.migration_plan is not None
        and isinstance(governance, dict)
        and "pqc_migration_plan" in governance
        and governance["pqc_migration_plan"]
        != request.integration.migration_plan
    ):
        raise ValueError(
            "Conflicting migration_plan values between "
            "integration and node_details"
        )

    preview = preview_integration(
        PreviewRequest(
            baseline_score=request.baseline_score,
            existing_node_ids=request.existing_node_ids,
            integration=request.integration,
        )
    )

    conversion = convert_vendor_to_node(
        VendorNodeRequest(
            integration=request.integration,
            node_id=request.node_id,
            node_details=request.node_details,
        )
    )

    result = {
        **preview,
        "node_validation_status": conversion["status"],
        "node_missing_fields": conversion["missing_fields"],
        "qros_findings": [],
    }

    if conversion["status"] != "ready":
        result["score_explanation"] = (
            "QROS node details are incomplete; "
            "estimated score was not calculated."
        )
        return result

    if request.baseline is None:
        result["score_explanation"] = (
            "Baseline pillar scores and node count "
            "are required for incremental scoring."
        )
        return result

    proposed_node = Node.model_validate(conversion["node"])

    # Prevent duplicate node IDs.
    if request.node_id in request.existing_node_ids:
        raise ValueError(
            f"Proposed node ID already exists: {request.node_id}"
        )

    # Validate the baseline against the QROS rubric.
    baseline_composite = sum(
        request.baseline.pillar_scores[name] * pillar.weight
        for name, pillar in rubric.pillars.items()
    )

    if request.baseline.critical_failure_present:
        baseline_composite = min(
            baseline_composite,
            rubric.aggregation.critical_cap,
        )

    if abs(round(baseline_composite, 1) - request.baseline_score) > 0.1:
        raise ValueError(
            "baseline_score does not match QROS baseline context"
        )


    scoring = calculate_incremental_score(
        baseline=request.baseline,
        proposed_node=proposed_node,
        rubric=rubric,
    )

    result.update({
        "estimated_score": scoring["estimated_score"],
        "score_delta": scoring["score_delta"],
        "score_status": "calculated",
        "score_explanation": (
            "Estimated using QROS incremental scoring "
            "under the unchanged-existing-nodes assumption."
        ),
        "proposed_pillar_scores": scoring[
            "proposed_pillar_scores"
        ],
        "critical_cap_applied": scoring[
            "critical_cap_applied"
        ],
        "qros_findings": scoring["findings"],
    })

    return result
