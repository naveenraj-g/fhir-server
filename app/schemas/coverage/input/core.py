"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.coverage import Coverage, CoveragePatch

_CREATE_EXAMPLE = {
    "resourceType": "Coverage",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/coverage",
            "value": "COV-1",
        }
    ],
    "status": "active",
    "type": {
        "coding": [
            {
                "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
                "code": "EHCPOL",
                "display": "extended healthcare",
            }
        ]
    },
    "policyHolder": {"type": "Patient", "display": "Example patient"},
    "subscriber": {"type": "Patient", "display": "Example patient"},
    "subscriberId": "SUB-0001",
    "beneficiary": {"type": "Patient", "display": "Example patient"},
    "dependent": "0",
    "relationship": {
        "coding": [
            {
                "system": "http://terminology.hl7.org/CodeSystem/subscriber-relationship",
                "code": "self",
            }
        ]
    },
    "period": {"start": "2026-01-01", "end": "2026-12-31"},
    "payor": [{"type": "Organization", "display": "Example insurer"}],
    "class": [
        {
            "type": {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/coverage-class",
                        "code": "group",
                    }
                ]
            },
            "value": "CB135",
            "name": "Corporate plan",
        }
    ],
    "order": 1,
}

_PATCH_EXAMPLE = {
    "status": "cancelled",
    "period": {"start": "2026-01-01", "end": "2026-06-30"},
}


class CoverageCreateSchema(Coverage):
    "POST body - a FHIR R4 Coverage resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class CoveragePatchSchema(CoveragePatch):
    "PATCH body - a partial FHIR R4 Coverage (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
