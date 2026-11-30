"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.insurance_plan import InsurancePlan, InsurancePlanPatch

_CREATE_EXAMPLE = {
    "resourceType": "InsurancePlan",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/insurance-plan",
            "value": "PLAN-1",
        }
    ],
    "status": "active",
    "type": [
        {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/insurance-plan-type",
                    "code": "medical",
                }
            ]
        }
    ],
    "name": "Gold Health Plan",
    "alias": ["Gold"],
    "period": {"start": "2026-01-01"},
    "ownedBy": {"type": "Organization", "display": "Example insurer"},
    "administeredBy": {"type": "Organization", "display": "Example administrator"},
    "contact": [
        {
            "address": {
                "use": "work",
                "line": ["1 Main Street"],
                "city": "Chennai",
                "country": "IN",
            }
        }
    ],
    "coverage": [
        {"type": {"text": "Medical"}, "benefit": [{"type": {"text": "Consultation"}}]}
    ],
}

_PATCH_EXAMPLE = {"status": "retired"}


class InsurancePlanCreateSchema(InsurancePlan):
    "POST body - a FHIR R4 InsurancePlan resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class InsurancePlanPatchSchema(InsurancePlanPatch):
    "PATCH body - a partial FHIR R4 InsurancePlan (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
