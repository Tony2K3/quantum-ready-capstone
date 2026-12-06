
"""Validate vendor data before QROS node conversion."""

from __future__ import annotations

from pydantic import BaseModel, Field
from qros.models import Node

from .lightweight import IntegrationInput


class VendorNodeRequest(BaseModel):
    integration: IntegrationInput
    node_id: str = Field(min_length=1)

    # Complete QROS-compatible attributes supplied by the client.
    node_details: dict = Field(default_factory=dict)



def convert_vendor_to_node(
    request: VendorNodeRequest,
) -> dict:
    integration = request.integration
    details = request.node_details

    required_fields = (
        "type",
        "os.family",
        "os.eol_date",
        "compute.crypto_libraries",
        "network.exposure",
        "network.protocols",
        "security.key_management.type",
        "security.key_management.rotation_policy_days",
        "security.crypto_agility",
        "security.certificates",
        "governance.owner",
        "governance.inventory_status",
        "governance.pqc_migration_plan",
        "governance.data_classification",
    )

    def get_nested(data, path):
        current = data

        for part in path.split("."):
            if not isinstance(current, dict):
                return None
            current = current.get(part)

        return current

    missing = [
        field
        for field in required_fields
        if get_nested(details, field) is None
        or get_nested(details, field) == ""
    ]

    if missing:
        return {
            "status": "insufficient_data",
            "node": None,
            "missing_fields": missing,
            "message": (
                "Additional infrastructure attributes are "
                "required for reliable QROS scoring."
            ),
        }

    node_data = {
        **details,
        "id": request.node_id,
        "name": integration.name,
    }

    node = Node.model_validate(node_data)

    return {
        "status": "ready",
        "node": node.model_dump(mode="json"),
        "missing_fields": [],
        "message": "Vendor node validated successfully.",
    }
