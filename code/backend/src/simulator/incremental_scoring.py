
"""Incremental QROS scoring for one proposed new node.

Assumptions:
- Existing nodes are unchanged.
- The baseline uses the same rubric version.
- All registered checks are node-local.
- Missing vendor attributes must not be silently defaulted.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator
from qros.checks import CHECKS
from qros.models import Node, Topology
from qros.rubric import Rubric


class BaselineContext(BaseModel):
    node_count: int = Field(gt=0)
    pillar_scores: dict[str, float]
    critical_failure_present: bool

    @model_validator(mode="after")
    def validate_scores(self):
        if any(not 0 <= score <= 100
               for score in self.pillar_scores.values()):
            raise ValueError("Pillar scores must be between 0 and 100")
        return self


def calculate_incremental_score(
    baseline: BaselineContext,
    proposed_node: Node,
    rubric: Rubric,
) -> dict:
    """Calculate the score after adding exactly one node."""

    expected = set(rubric.pillars)
    if set(baseline.pillar_scores) != expected:
        raise ValueError(
            "Baseline pillars must match the rubric exactly"
        )

    # Current QROS checks only inspect the node itself.
    # Revisit this optimization if topology-dependent checks are added.
    placeholder = Topology(
        organization="simulation",
        nodes=[proposed_node],
    )

    node_scores: dict[str, float] = {}
    proposed_pillars: dict[str, float] = {}
    findings: list[dict] = []

    critical_failure = baseline.critical_failure_present

    for pillar_name, pillar in rubric.pillars.items():
        earned = 0.0

        for check in pillar.checks:
            evaluator = CHECKS.get(check.id)
            if evaluator is None:
                raise ValueError(
                    f"Unknown check implementation: {check.id}"
                )

            passed = evaluator(proposed_node, placeholder)

            if passed:
                earned += check.points
            else:
                findings.append({
                    "check_id": check.id,
                    "title": check.title,
                    "severity": check.severity,
                    "remediation": check.remediation,
                })

                if check.severity == "critical":
                    critical_failure = True

        node_scores[pillar_name] = round(earned, 1)

        old = baseline.pillar_scores[pillar_name]
        n = baseline.node_count

        proposed_pillars[pillar_name] = (
            n * old + earned
        ) / (n + 1)

    current_composite = sum(
        baseline.pillar_scores[name] * pillar.weight
        for name, pillar in rubric.pillars.items()
    )

    proposed_composite = sum(
        proposed_pillars[name] * pillar.weight
        for name, pillar in rubric.pillars.items()
    )

    cap = rubric.aggregation.critical_cap

    current_score = (
        min(current_composite, cap)
        if baseline.critical_failure_present
        else current_composite
    )

    proposed_score = (
        min(proposed_composite, cap)
        if critical_failure
        else proposed_composite
    )

    current_score = round(current_score, 1)
    proposed_score = round(proposed_score, 1)

    return {
        "baseline_score": current_score,
        "estimated_score": proposed_score,
        "score_delta": round(
            proposed_score - current_score, 1
        ),
        "node_scores": node_scores,
        "proposed_pillar_scores": {
            name: round(value, 1)
            for name, value in proposed_pillars.items()
        },
        "critical_cap_applied": (
            critical_failure and proposed_composite > cap
        ),
        "findings": findings,
        "is_hypothetical": True,
        "scoring_method": "qros_incremental_v1",
    }
