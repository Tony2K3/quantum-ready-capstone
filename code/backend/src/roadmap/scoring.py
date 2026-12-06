"""
Roadmap scoring: scores each application with Jev across five independent
quantum-readiness dimensions and maps the answers to ApplicationPriority
objects for the LLM context.

The roadmap owns the questions, the per-application state and how scores
become priorities. Sending them to Jev is the shared client's job (src/analysis),
which the simulator can use with its own questions.
"""

from __future__ import annotations

from ..analysis import Answers, JevClient, JevQuestion, ask_many
from .models.application import Application
from .models.enterprise_architecture import EnterpriseArchitecture
from .models.priority import ApplicationPriority, PriorityLevel

# Jev question definitions

ROADMAP_QUESTIONS: dict[str, JevQuestion] = {
    "quantum_vulnerability": JevQuestion(
        instructions=(
            "How vulnerable is this application's current cryptographic setup "
            "to quantum attacks, considering its protocols, algorithms, key "
            "management, and PQC readiness state?"
        ),
        criteria=[
            "Modern or PQC-capable cryptography already in place or actively in progress",
            "Standard classical cryptography — not immediately vulnerable but not quantum-ready",
            "Weak or outdated cryptographic setup with significant quantum exposure",
        ],
    ),
    "data_exposure_risk": JevQuestion(
        instructions=(
            "How exposed is this application's data to harvest-now-decrypt-later "
            "(HNDL) attacks, where an adversary captures encrypted data today to "
            "decrypt once quantum computers are available?"
        ),
        criteria=[
            "Minimal — non-sensitive data or very short retention period",
            "Moderate — sensitive data with medium retention period",
            "High — highly sensitive data with long retention, HNDL is a realistic threat",
        ],
    ),
    "business_impact": JevQuestion(
        instructions=(
            "How severe would the business impact be if this application's "
            "cryptography was compromised by a quantum attack?"
        ),
        criteria=[
            "Low — non-critical application, limited downstream consequences",
            "Moderate — important application with some downstream business impact",
            "Severe — critical application, compromise would have major business consequences",
        ],
    ),
    "migration_complexity": JevQuestion(
        instructions=(
            "How complex would it be to migrate this application to "
            "post-quantum cryptography, considering its crypto agility, "
            "vendor dependencies, and technical stack?"
        ),
        criteria=[
            "Straightforward — crypto-agile, modern stack, low vendor dependency",
            "Moderate — some rework needed, possible vendor coordination required",
            "Complex — not crypto-agile, legacy stack, high vendor dependency",
        ],
    ),
    "dependency_risk": JevQuestion(
        instructions=(
            "How much would migrating this application to PQC disrupt other "
            "applications that depend on it?"
        ),
        criteria=[
            "Isolated — few or no other applications depend on this one",
            "Moderate — some applications depend on this one, migration needs coordination",
            "High — many critical applications depend on this one, sequencing is essential",
        ],
    ),
}

# Weights for combining scores into a single priority_score (must sum to 1.0)
_WEIGHTS: dict[str, float] = {
    "quantum_vulnerability": 0.25,
    "data_exposure_risk":    0.25,
    "business_impact":       0.25,
    "migration_complexity":  0.15,
    "dependency_risk":       0.10,
}

# Priority level thresholds (priority_score is 0-100)
_THRESHOLDS: list[tuple[float, PriorityLevel]] = [
    (75.0, "Critical"),
    (55.0, "High"),
    (35.0, "Medium"),
    (0.0,  "Low"),
]

# Fields checked for missing data
_TRACKED_FIELDS = [
    "business_criticality",
    "data_sensitivity",
    "data_longevity",
    "vendor_dependency",
    "owner",
    "network_exposure",
    "network_protocols",
    "crypto_agility",
    "key_management_type",
    "cryptographic_dependencies",
]


# state builder

def _build_state(
    app: Application,
    architecture: EnterpriseArchitecture,
) -> dict:
    """Build the Jev state for a single application, including connection context."""
    app_lookup = {a.id: a.name for a in architecture.applications}

    depends_on = [
        {
            "application": app_lookup.get(c.target_application_id, c.target_application_id),
            "relationship": c.relationship,
            "dependency_type": c.dependency_type,
        }
        for c in architecture.connections
        if c.source_application_id == app.id
    ]

    depended_on_by = [
        {
            "application": app_lookup.get(c.source_application_id, c.source_application_id),
            "relationship": c.relationship,
            "dependency_type": c.dependency_type,
        }
        for c in architecture.connections
        if c.target_application_id == app.id
    ]

    return {
        "id": app.id,
        "name": app.name,
        "business_criticality": app.business_criticality,
        "data_sensitivity": app.data_sensitivity,
        "data_longevity": app.data_longevity,
        "vendor_dependency": app.vendor_dependency,
        "owner": app.owner,
        "deployment_environment": app.deployment_environment,
        "network_exposure": app.network_exposure,
        "network_protocols": app.network_protocols,
        "crypto_agility": app.crypto_agility,
        "key_management_type": app.key_management_type,
        "cryptographic_dependencies": app.cryptographic_dependencies,
        "pqc_readiness": app.pqc_readiness,
        "depends_on": depends_on,
        "depended_on_by": depended_on_by,
    }


# Mapping helpers

def _priority_score(answers: Answers) -> float:
    """Compute a 0-100 priority score from Jev's dimension scores."""
    return sum(
        ROADMAP_QUESTIONS[q].normalized(answers[q]) * weight
        for q, weight in _WEIGHTS.items()
        if q in answers
    ) * 100.0


def _priority_level(score: float) -> PriorityLevel:
    for threshold, level in _THRESHOLDS:
        if score >= threshold:
            return level
    return "Low"


def _build_key_factors(app_id: str, answers: Answers) -> list[str]:
    """
    Build key_factors from Jev's scores.
    Only includes dimensions that scored above their midpoint.
    Uses the criteria text for the nearest level as the description.
    """
    factors = []
    for question_id, answer in answers.items():
        question = ROADMAP_QUESTIONS[question_id]
        if answer.score > question.max_score / 2:
            factors.append(
                f"{app_id}.{question_id} = {answer.score:.1f}/{question.max_score:.0f} "
                f"— {question.criterion_for(answer)}"
            )
    return factors


def _detect_missing_fields(app: Application) -> list[str]:
    """Return field references for any Application fields that are None."""
    return [
        f"{app.id}.{field}"
        for field in _TRACKED_FIELDS
        if getattr(app, field) is None
    ]


"""def _to_priority(app: Application, answers: Answers) -> ApplicationPriority:
    score = _priority_score(answers)
    return ApplicationPriority(
        application_id=app.id,
        application_name=app.name,
        priority_level=_priority_level(score),
        priority_score=round(score, 1),
        key_factors=_build_key_factors(app.id, answers),
        missing_fields=_detect_missing_fields(app),
    )"""

def _to_priority(
    app: Application,
    answers: Answers,
) -> ApplicationPriority:
    score = _priority_score(answers)

    return ApplicationPriority(
        application_id=app.id,
        application_name=app.name,
        priority_level=_priority_level(score),
        priority_score=round(score, 1),
        dimension_scores={
            question_id: ROADMAP_QUESTIONS[question_id].normalized(answer)
            for question_id, answer in answers.items()
        },
        key_factors=_build_key_factors(app.id, answers),
        missing_fields=_detect_missing_fields(app),
    )


# Public API

def score_applications(
    architecture: EnterpriseArchitecture,
    client: JevClient,
    max_workers: int = 10,
) -> list[ApplicationPriority]:
    """
    Score all applications in the architecture via Jev.

    One Jev request per application, sent concurrently. Results are returned
    sorted highest priority first.

    Args:
        architecture: The validated enterprise architecture input.
        client:       Shared JevClient (e.g. JevClient.from_env()).
        max_workers:  Max concurrent Jev calls. Default 10.

    Raises:
        JevError: if any application could not be scored.
    """
    states = {app.id: _build_state(app, architecture) for app in architecture.applications}
    answers = ask_many(client, states, ROADMAP_QUESTIONS, max_workers=max_workers)
    priorities = [_to_priority(app, answers[app.id]) for app in architecture.applications]
    return sorted(priorities, key=lambda p: p.priority_score, reverse=True)
