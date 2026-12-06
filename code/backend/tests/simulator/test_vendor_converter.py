
import pytest
from pydantic import ValidationError

from src.simulator.vendor_converter import (
    VendorNodeRequest,
    convert_vendor_to_node,
)


def make_request(node_details=None):
    return VendorNodeRequest(
        node_id="vendor-01",
        integration={
            "name": "PQC Vendor A",
            "integration_type": "API Service",
            "pqc_supported": True,
            "encryption": "ML-KEM-768",
            "tls_version": "1.3",
            "crypto_agility": True,
            "migration_plan": True,
        },
        node_details=node_details or {},
    )


def test_missing_node_details():
    result = convert_vendor_to_node(make_request())

    assert result["status"] == "insufficient_data"
    assert result["node"] is None
    assert "os.family" in result["missing_fields"]


def test_valid_vendor_conversion():
    request = make_request({
        "type": "cloud",
        "os": {
            "family": "linux",
            "eol_date": "2030-12-31",
        },
        "compute": {
            "crypto_libraries": [{
                "name": "OpenSSL",
                "version": "3.5",
                "pqc_capable": True,
            }]
        },
        "network": {
            "exposure": "internal",
            "protocols": [{
                "name": "tls",
                "version": "1.3",
                "key_exchange": ["ML-KEM-768"],
            }],
        },
        "security": {
            "key_management": {
                "type": "kms",
                "rotation_policy_days": 90,
            },
            "crypto_agility": True,
            "certificates": [{
                "signature_algorithm": "ML-DSA-65",
            }],
        },
        "governance": {
            "owner": "Security Team",
            "inventory_status": "complete",
            "pqc_migration_plan": True,
            "data_classification": "internal",
        },
    })

    result = convert_vendor_to_node(request)

    assert result["status"] == "ready"
    assert result["node"]["id"] == "vendor-01"
    assert result["node"]["name"] == "PQC Vendor A"
    assert result["missing_fields"] == []



def test_invalid_node_type():
    request = make_request({
        "type": "invalid_type",
        "os": {
            "family": "linux",
            "eol_date": "2030-12-31",
        },
        "compute": {
            "crypto_libraries": [{
                "name": "OpenSSL",
                "version": "3.5",
                "pqc_capable": True,
            }],
        },
        "network": {
            "exposure": "internal",
            "protocols": [{
                "name": "tls",
                "version": "1.3",
                "key_exchange": ["ML-KEM-768"],
            }],
        },
        "security": {
            "key_management": {
                "type": "kms",
                "rotation_policy_days": 90,
            },
            "crypto_agility": True,
            "certificates": [{
                "signature_algorithm": "ML-DSA-65",
            }],
        },
        "governance": {
            "owner": "Security Team",
            "inventory_status": "complete",
            "pqc_migration_plan": True,
            "data_classification": "internal",
        },
    })

    with pytest.raises(ValidationError):
        convert_vendor_to_node(request)


def test_incomplete_security_data_rejected():
    request = make_request({
        "type": "cloud",
        "os": {
            "family": "linux",
            "eol_date": "2030-12-31",
        },
        "compute": {
            "crypto_libraries": [],
        },
        "network": {
            "exposure": "internal",
            "protocols": [],
        },
        "security": {},
        "governance": {
            "owner": "Security Team",
            "inventory_status": "complete",
            "pqc_migration_plan": True,
            "data_classification": "internal",
        },
    })

    result = convert_vendor_to_node(request)

    assert result["status"] == "insufficient_data"
    assert result["node"] is None
    assert "security.crypto_agility" in result["missing_fields"]
    assert (
        "security.key_management.type"
        in result["missing_fields"]
    )
