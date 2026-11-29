"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.coverage_eligibility_response import (
    CoverageEligibilityResponse,
    CoverageEligibilityResponsePatch,
)

_CREATE_EXAMPLE = {
    "resourceType": "CoverageEligibilityResponse",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/eligibility",
            "value": "RESP-1",
        }
    ],
    "status": "active",
    "purpose": ["validation", "benefits"],
    "patient": {"type": "Patient", "display": "Example patient"},
    "servicedDate": "2026-01-20",
    "created": "2026-01-16",
    "requestor": {"type": "Organization", "display": "Example hospital"},
    "request": {
        "type": "CoverageEligibilityRequest",
        "display": "Example eligibility request",
    },
    "outcome": "complete",
    "disposition": "Policy is in force",
    "insurer": {"type": "Organization", "display": "Example insurer"},
    "insurance": [
        {
            "coverage": {"type": "Coverage", "display": "Example cover"},
            "inforce": True,
            "item": [
                {
                    "category": {
                        "coding": [
                            {
                                "system": "http://terminology.hl7.org/CodeSystem/ex-benefitcategory",
                                "code": "30",
                            }
                        ]
                    },
                    "benefit": [
                        {
                            "type": {
                                "coding": [
                                    {
                                        "system": "http://terminology.hl7.org/CodeSystem/benefit-type",
                                        "code": "benefit",
                                    }
                                ]
                            },
                            "allowedMoney": {"value": 500000, "currency": "INR"},
                        }
                    ],
                }
            ],
        }
    ],
}

_PATCH_EXAMPLE = {"status": "cancelled"}


class CoverageEligibilityResponseCreateSchema(CoverageEligibilityResponse):
    "POST body - a FHIR R4 CoverageEligibilityResponse resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class CoverageEligibilityResponsePatchSchema(CoverageEligibilityResponsePatch):
    "PATCH body - a partial FHIR R4 CoverageEligibilityResponse (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
