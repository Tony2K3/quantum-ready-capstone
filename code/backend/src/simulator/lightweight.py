
"""Fast, non-destructive preliminary review of one proposed integration.

This is NOT a full QROS assessment. It deliberately does not produce a
new enterprise readiness score without an approved scoring methodology.
"""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class IntegrationInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    integration_type: str = Field(min_length=1, max_length=100)
    connected_to: list[str] = Field(default_factory=list, max_length=25)
    pqc_supported: bool | None = None
    encryption: str | None = Field(default=None, max_length=120)
    tls_version: str | None = Field(default=None, max_length=30)
    crypto_agility: bool | None = None
    migration_plan: bool | None = None

    @field_validator("connected_to")
    @classmethod
    def unique_connections(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("Connected node IDs cannot be blank")
        if len(value) != len(set(value)):
            raise ValueError("Connected node IDs must be unique")
        return value


class PreviewRequest(BaseModel):
    baseline_score: float = Field(ge=0, le=100)
    existing_node_ids: list[str] = Field(
        default_factory=list, max_length=10000
    )
    integration: IntegrationInput


class PreviewFinding(BaseModel):
    code: str
    severity: str
    message: str
    recommendation: str


def preview_integration(request: PreviewRequest) -> dict:
    """Evaluate proposed integration attributes without I/O or mutation."""
    item = request.integration

    if item.connected_to and not request.existing_node_ids:
        raise ValueError(
            "existing_node_ids is required when connected_to is provided"
        )

    unknown = sorted(
        set(item.connected_to) - set(request.existing_node_ids)
    )
    if unknown:
        raise ValueError(
            f"Unknown connected node IDs: {', '.join(unknown)}"
        )

    findings: list[PreviewFinding] = []
    missing: list[str] = []

    def add(
        code: str,
        severity: str,
        message: str,
        recommendation: str,
    ) -> None:
        findings.append(
            PreviewFinding(
                code=code,
                severity=severity,
                message=message,
                recommendation=recommendation,
            )
        )

    if item.pqc_supported is None:
        missing.append("pqc_supported")
        add(
            "PQC-UNKNOWN",
            "unknown",
            "PQC support is not specified.",
            "Confirm vendor support for applicable "
            "NIST-standardized PQC algorithms.",
        )
    elif not item.pqc_supported:
        add(
            "PQC-NOT-SUPPORTED",
            "high",
            "Vendor reports no PQC support.",
            "Request a PQC migration plan and "
            "evaluate alternative products.",
        )

    if not item.encryption:
        missing.append("encryption")
        add(
            "ENCRYPTION-UNKNOWN",
            "unknown",
            "Encryption or key exchange details are missing.",
            "Provide protocols and algorithms used by this integration.",
        )
    elif not any(
        token in item.encryption.upper()
        for token in ("ML-KEM", "ML-DSA", "SLH-DSA")
    ):
        add(
            "ENCRYPTION-REVIEW",
            "review",
            "Specified encryption does not establish PQC compatibility.",
            "Verify quantum-safe key establishment "
            "and signatures where applicable.",
        )

    if not item.tls_version:
        missing.append("tls_version")
    elif item.tls_version.strip().lower() not in (
        "1.3", "tls 1.3", "tls1.3"
    ):
        add(
            "TLS-REVIEW",
            "review",
            "TLS version should be reviewed.",
            "Confirm protocol compatibility and "
            "the approved transport security policy.",
        )

    for key, value, description in (
        (
            "crypto_agility",
            item.crypto_agility,
            "crypto-agility support",
        ),
        (
            "migration_plan",
            item.migration_plan,
            "a documented PQC migration plan",
        ),
    ):
        if value is None:
            missing.append(key)
        elif value is False:
            add(
                key.upper().replace("_", "-"),
                "review",
                f"Vendor does not report {description}.",
                f"Request evidence of {description}.",
            )

    if not item.connected_to:
        missing.append("connected_to")
        add(
            "DEPENDENCIES-UNKNOWN",
            "unknown",
            "No existing systems are linked to this integration.",
            "Identify affected systems before an architecture review.",
        )

    status = (
        "high_risk"
        if any(f.severity == "high" for f in findings)
        else (
            "needs_review"
            if findings or missing
            else "preliminary_pass"
        )
    )

    return {
        "integration_name": item.name,
        "baseline_score": request.baseline_score,
        "estimated_score": None,
        "score_delta": None,
        "score_status": "not_calculated",
        "score_explanation": (
            "An enterprise-wide score requires an approved "
            "incremental scoring model and sufficient baseline context."
        ),
        "status": status,
        "affected_node_ids": sorted(item.connected_to),
        "missing_fields": sorted(set(missing)),
        "findings": [f.model_dump() for f in findings],
        "is_hypothetical": True,
    }
