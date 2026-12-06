"""Non-destructive integration preview using shared JEV scoring."""

from pydantic import BaseModel, Field, model_validator

from ..analysis import JevClient
from ..roadmap.models.application import Application
from ..roadmap.models.connection import Connection
from ..roadmap.models.enterprise_architecture import EnterpriseArchitecture
from ..roadmap.models.priority import ApplicationPriority
from ..roadmap.scoring import score_applications


class JevPreviewRequest(BaseModel):
    architecture: EnterpriseArchitecture
    proposed_application: Application
    proposed_connections: list[Connection] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def validate_application_ids(self):
        ids = [app.id for app in self.architecture.applications]

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate application IDs")

        if self.proposed_application.id in ids:
            raise ValueError("Proposed application already exists")

        return self


class JevPreviewResult(BaseModel):
    baseline_priorities: list[ApplicationPriority]
    simulated_priorities: list[ApplicationPriority]
    proposed_application_priority: ApplicationPriority

    baseline_priority_score: float
    simulated_priority_score: float
    priority_score_delta: float

    baseline_readiness_score: float
    simulated_readiness_score: float
    readiness_score_delta: float
    proposed_application_readiness: float


def build_proposed_architecture(
    request: JevPreviewRequest,
) -> EnterpriseArchitecture:
    """Create a temporary architecture without modifying the original."""

    architecture = request.architecture.model_copy(deep=True)

    architecture.applications.append(
        request.proposed_application.model_copy(deep=True)
    )

    architecture.connections.extend(
        connection.model_copy(deep=True)
        for connection in request.proposed_connections
    )

    return EnterpriseArchitecture.model_validate(
        architecture.model_dump()
    )


def average_priority(
    priorities: list[ApplicationPriority],
) -> float:
    if not priorities:
        raise ValueError("Cannot score an empty architecture")

    return sum(
        item.priority_score for item in priorities
    ) / len(priorities)



def run_jev_integration_preview(
    request: JevPreviewRequest,
    client: JevClient,
) -> JevPreviewResult:
    """Compare baseline and proposed architectures using shared scoring."""

    if not request.architecture.applications:
        raise ValueError("Baseline architecture cannot be empty")

    proposed = build_proposed_architecture(request)

    baseline_priorities = score_applications(
        request.architecture.model_copy(deep=True),
        client,
    )

    simulated_priorities = score_applications(
        proposed,
        client,
    )

    baseline_score = average_priority(baseline_priorities)
    simulated_score = average_priority(simulated_priorities)

    baseline_readiness = average_readiness(baseline_priorities)
    simulated_readiness = average_readiness(simulated_priorities)

    proposed_priority = next(
        item for item in simulated_priorities
        if item.application_id == request.proposed_application.id
    )

    return JevPreviewResult(
        baseline_priorities=baseline_priorities,
        simulated_priorities=simulated_priorities,
        proposed_application_priority=proposed_priority,

        baseline_priority_score=round(baseline_score, 2),
        simulated_priority_score=round(simulated_score, 2),
        priority_score_delta=round(
            simulated_score - baseline_score, 2
        ),

        baseline_readiness_score=round(baseline_readiness, 2),
        simulated_readiness_score=round(simulated_readiness, 2),
        readiness_score_delta=round(
            simulated_readiness - baseline_readiness, 2
        ),
        proposed_application_readiness=round(
            application_readiness(proposed_priority), 2
        ),
    )


def application_readiness(
    priority: ApplicationPriority,
) -> float:
    """Calculate provisional readiness from quantum vulnerability."""

    vulnerability = priority.dimension_scores.get(
        "quantum_vulnerability"
    )

    if vulnerability is None:
        raise ValueError(
            f"Missing quantum vulnerability score for "
            f"{priority.application_id}"
        )

    if not 0.0 <= vulnerability <= 1.0:
        raise ValueError(
            f"Invalid quantum vulnerability score for "
            f"{priority.application_id}"
        )

    return (1.0 - vulnerability) * 100.0


def average_readiness(
    priorities: list[ApplicationPriority],
) -> float:
    """Calculate provisional mean application readiness."""

    if not priorities:
        raise ValueError("Cannot score an empty architecture")

    return sum(
        application_readiness(item)
        for item in priorities
    ) / len(priorities)