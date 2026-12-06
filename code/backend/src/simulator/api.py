
"""HTTP API for the Quantinnel simulation engine."""

import os
from functools import lru_cache
from pathlib import Path

import yaml
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, ValidationError
from qros.models import Node, Topology
from qros.rubric import load_rubric

from ..analysis import JevClient, JevError
from .incremental_scoring import (
    BaselineContext,
    calculate_incremental_score,
)
from .integration_preview import (
    IntegrationPreviewRequest,
    run_integration_preview,
)
from .jev_integration_preview import (
    JevPreviewRequest,
    JevPreviewResult,
    run_jev_integration_preview,
)
from .lightweight import PreviewRequest, preview_integration
from .scenarios import list_scenarios, simulate
from .vendor_converter import (
    VendorNodeRequest,
    convert_vendor_to_node,
)

DEFAULT_TOPOLOGY = (
    Path(__file__).resolve().parents[4]
    / "quantumready-os"
    / "examples"
    / "example_topology.yaml"
)

app = FastAPI(
    title="Quantinnel Simulation API",
    version="0.2.0",
)

DEFAULT_RUBRIC = (
    Path(__file__).resolve().parents[4]
    / "quantumready-os"
    / "qros"
    / "rubric_data"
    / "rubric_v1.yaml"
)


class SimulationRequest(BaseModel):
    scenario: str = "pqc-hardening"
    node_id: str = Field(min_length=1)
    topology: Topology


@lru_cache(maxsize=1)
def get_rubric():
    path = Path(os.environ.get("QROS_RUBRIC_PATH", DEFAULT_RUBRIC))
    return load_rubric(str(path))


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "quantinnel-simulator",
    }


@app.get("/api/simulations/scenarios")
def get_scenarios():
    return {"scenarios": list_scenarios()}


@app.post("/api/simulations")
def run_simulation(request: SimulationRequest):
    if request.scenario not in list_scenarios():
        raise HTTPException(
            status_code=400,
            detail=f"Unknown scenario: {request.scenario}",
        )

    try:
        result = simulate(
            topology=request.topology,
            rubric=get_rubric(),
            scenario=request.scenario,
            node_id=request.node_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (OSError, ValidationError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Simulation configuration error",
        ) from exc

    return {
        "scenario": result.scenario,
        "node_id": result.node_id,
        "current_score": result.current.composite_score,
        "proposed_score": result.proposed.composite_score,
        "score_delta": result.score_delta,
        "current_failing_findings": len(
            result.current.failing_findings()
        ),
        "proposed_failing_findings": len(
            result.proposed.failing_findings()
        ),
        "failing_findings_delta": result.failing_findings_delta,
        "current_pillars": {
            name: pillar.score
            for name, pillar in result.current.pillars.items()
        },
        "proposed_pillars": {
            name: pillar.score
            for name, pillar in result.proposed.pillars.items()
        },
        "current_critical_cap_applied": (
            result.current.critical_cap_applied
        ),
        "proposed_critical_cap_applied": (
            result.proposed.critical_cap_applied
        ),
        "direct_related_node_ids": result.direct_related_node_ids,
        "all_related_node_ids": result.all_related_node_ids,
    }

@app.post("/api/simulations/demo")
def run_demo_simulation():
    try:
        with open(DEFAULT_TOPOLOGY, "r", encoding="utf-8") as file:
            topology_data = yaml.safe_load(file)

        request = SimulationRequest(
            scenario="pqc-hardening",
            node_id="edge-gw-01",
            topology=Topology.model_validate(topology_data),
        )

        return run_simulation(request)

    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to load demo topology: {exc}",
        ) from exc

    
@app.post("/api/simulations/preview")
def preview_simulation(request: PreviewRequest):
    """Lightweight ARB preview without full QROS scoring."""
    try:
        return preview_integration(request)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc


class IncrementalScoreRequest(BaseModel):
    baseline: BaselineContext
    proposed_node: Node



@app.post("/api/simulations/incremental-score")
def incremental_score(request: IncrementalScoreRequest):
    try:
        return calculate_incremental_score(
            baseline=request.baseline,
            proposed_node=request.proposed_node,
            rubric=get_rubric(),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc
    except (OSError, ValidationError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Simulation configuration error",
        ) from exc


@app.post("/api/simulations/vendor/validate")
def validate_vendor(request: VendorNodeRequest):
    try:
        return convert_vendor_to_node(request)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=exc.errors(
                include_context=False,
                include_input=False,
            ),
        ) from exc


@app.post("/api/simulations/integration-preview")
def integration_preview(request: IntegrationPreviewRequest):
    try:
        return run_integration_preview(
            request=request,
            rubric=get_rubric(),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc
    except (OSError, yaml.YAMLError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Simulation configuration error",
        ) from exc

@app.post(
    "/api/simulations/jev/integration-preview",
    response_model=JevPreviewResult,
)
def jev_integration_preview(request: JevPreviewRequest):
    """Preview application integration using shared JEV scoring."""

    try:
        client = JevClient.from_env()
    except (JevError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="JEV service is not configured",
        ) from exc

    try:
        return run_jev_integration_preview(
            request=request,
            client=client,
        )
    except JevError as exc:
        raise HTTPException(
            status_code=502,
            detail="JEV scoring service failed",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc