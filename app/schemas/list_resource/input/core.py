"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.list_resource import List, ListPatch

_CREATE_EXAMPLE = {
    "resourceType": "List",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/list",
            "value": "LIST-1",
        }
    ],
    "status": "current",
    "mode": "working",
    "title": "Current problems",
    "code": {
        "coding": [
            {
                "system": "http://loinc.org",
                "code": "11450-4",
                "display": "Problem list - Reported",
            }
        ]
    },
    "subject": {"type": "Patient", "display": "Example patient"},
    "encounter": {"type": "Encounter", "display": "Example encounter"},
    "date": "2026-01-15T10:00:00Z",
    "source": {"type": "Practitioner", "display": "Example practitioner"},
    "note": [{"text": "Reviewed with the patient."}],
    "entry": [
        {"date": "2026-01-15", "item": {"type": "Condition", "display": "Hypertension"}}
    ],
}

_PATCH_EXAMPLE = {"status": "retired", "title": "Problems (retired)"}


class ListCreateSchema(List):
    "POST body - a FHIR R4 List resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class ListPatchSchema(ListPatch):
    "PATCH body - a partial FHIR R4 List (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
