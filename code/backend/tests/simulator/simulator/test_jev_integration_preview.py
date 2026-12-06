from unittest.mock import Mock, patch

import pytest

from src.roadmap.models.application import Application
from src.roadmap.models.enterprise_architecture import EnterpriseArchitecture
from src.roadmap.models.priority import ApplicationPriority
from src.simulator.jev_integration_preview import (
    JevPreviewRequest,
    application_readiness,
    average_priority,
    average_readiness,
    build_proposed_architecture,
    run_jev_integration_preview,
)


@pytest.fixture
def preview_request():
    return JevPreviewRequest(
        architecture=EnterpriseArchitecture(
            applications=[
                Application(
                    id="APP-001",
                    name="Existing Application",
                    pqc_readiness="Ready",
                    crypto_agility=True,
                )
            ],
            connections=[],
        ),
        proposed_application=Application(
            id="APP-002",
            name="Legacy Application",
            pqc_readiness="Not Ready",
            crypto_agility=False,
            cryptographic_dependencies=["RSA-2048"],
        ),
    )


def make_priority(app_id, name, score, vulnerability=0.2):
    return ApplicationPriority(
        application_id=app_id,
        application_name=name,
        priority_score=score,
        priority_level="High" if score >= 55 else "Low",
        dimension_scores={
            "quantum_vulnerability": vulnerability,
        },
        key_factors=[],
        missing_fields=[],
    )

def test_build_proposed_architecture(preview_request):
    proposed = build_proposed_architecture(preview_request)

    assert len(proposed.applications) == 2
    assert proposed.applications[-1].id == "APP-002"


def test_original_architecture_unchanged(preview_request):
    original = preview_request.architecture.model_dump()

    proposed = build_proposed_architecture(preview_request)
    proposed.applications[0].name = "Modified"

    assert preview_request.architecture.model_dump() == original


def test_duplicate_application_rejected(preview_request):
    with pytest.raises(ValueError, match="already exists"):
        JevPreviewRequest(
            architecture=preview_request.architecture,
            proposed_application=Application(
                id="APP-001",
                name="Duplicate Application",
            ),
        )


def test_average_priority():
    priorities = [
        make_priority("APP-001", "Existing", 20),
        make_priority("APP-002", "Proposed", 80),
    ]

    assert average_priority(priorities) == 50


def test_empty_priorities_rejected():
    with pytest.raises(ValueError):
        average_priority([])


@patch(
    "src.simulator.jev_integration_preview.score_applications"
)
def test_run_jev_integration_preview(
    mock_score, preview_request
):
    existing = make_priority(
        "APP-001", "Existing Application", 20,
        vulnerability=0.1,
    )
    proposed = make_priority(
        "APP-002", "Legacy Application", 80,
        vulnerability=0.9,
    )
    mock_score.side_effect = [
        [existing],
        [proposed, existing],
    ]

    original = preview_request.architecture.model_dump()

    result = run_jev_integration_preview(
        preview_request,
        Mock(),
    )

    assert result.baseline_priority_score == 20
    assert result.simulated_priority_score == 50
    assert result.priority_score_delta == 30
    assert result.baseline_readiness_score == 90
    assert result.simulated_readiness_score == 50
    assert result.readiness_score_delta == -40
    assert result.proposed_application_readiness == 10

    assert (
        result.proposed_application_priority.application_id
        == "APP-002"
    )

    assert mock_score.call_count == 2

    assert (
        preview_request.architecture.model_dump()
        == original
    )


@pytest.mark.parametrize(
    "vulnerability, expected",
    [
        (0.0, 100.0),
        (0.1, 90.0),
        (0.5, 50.0),
        (0.9, 10.0),
        (1.0, 0.0),
    ],
)
def test_application_readiness(vulnerability, expected):
    priority = make_priority(
        "APP-001", "Application", 20,
        vulnerability=vulnerability,
    )

    assert application_readiness(priority) == pytest.approx(expected)


def test_average_readiness():
    priorities = [
        make_priority("APP-001", "Existing", 20, 0.1),
        make_priority("APP-002", "Proposed", 80, 0.9),
    ]

    assert average_readiness(priorities) == pytest.approx(50.0)


def test_empty_readiness_rejected():
    with pytest.raises(ValueError, match="empty architecture"):
        average_readiness([])


def test_missing_vulnerability_rejected():
    priority = make_priority("APP-001", "Application", 20)
    priority.dimension_scores = {}

    with pytest.raises(ValueError, match="Missing quantum vulnerability"):
        application_readiness(priority)


@pytest.mark.parametrize("vulnerability", [-0.1, 1.1])
def test_invalid_vulnerability_rejected(vulnerability):
    priority = make_priority(
        "APP-001", "Application", 20,
        vulnerability=vulnerability,
    )

    with pytest.raises(ValueError, match="Invalid quantum vulnerability"):
        application_readiness(priority)
