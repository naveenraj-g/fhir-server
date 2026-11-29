"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.claim_response import ClaimResponse, ClaimResponsePatch

_CREATE_EXAMPLE = {
    "resourceType": "ClaimResponse",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/claim",
            "value": "RESP-1",
        }
    ],
    "status": "active",
    "type": {
        "coding": [
            {
                "system": "http://terminology.hl7.org/CodeSystem/claim-type",
                "code": "professional",
            }
        ]
    },
    "use": "claim",
    "patient": {"type": "Patient", "display": "Example patient"},
    "created": "2026-01-20",
    "insurer": {"type": "Organization", "display": "Example insurer"},
    "requestor": {"type": "Organization", "display": "Example hospital"},
    "request": {"type": "Claim", "display": "Example claim"},
    "outcome": "complete",
    "disposition": "Claim settled",
    "item": [
        {
            "itemSequence": 1,
            "adjudication": [
                {
                    "category": {
                        "coding": [
                            {
                                "system": "http://terminology.hl7.org/CodeSystem/adjudication",
                                "code": "benefit",
                            }
                        ]
                    },
                    "amount": {"value": 750, "currency": "INR"},
                }
            ],
        }
    ],
    "total": [
        {
            "category": {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/adjudication",
                        "code": "benefit",
                    }
                ]
            },
            "amount": {"value": 750, "currency": "INR"},
        }
    ],
    "payment": {
        "type": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/ex-paymenttype",
                    "code": "complete",
                }
            ]
        },
        "date": "2026-02-01",
        "amount": {"value": 750, "currency": "INR"},
    },
}

_PATCH_EXAMPLE = {"status": "cancelled"}


class ClaimResponseCreateSchema(ClaimResponse):
    "POST body - a FHIR R4 ClaimResponse resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class ClaimResponsePatchSchema(ClaimResponsePatch):
    "PATCH body - a partial FHIR R4 ClaimResponse (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
