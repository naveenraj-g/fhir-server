"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.adverse_event import AdverseEvent, AdverseEventPatch

_CREATE_EXAMPLE = {
    "resourceType": "AdverseEvent",
    "identifier": {
        "system": "https://fhir-server.dev/fhir/identifier-system/adverse-event",
        "value": "AE-1",
    },
    "actuality": "actual",
    "category": [{"text": "Product use error"}],
    "event": {"text": "Rash after medication"},
    "subject": {"type": "Patient", "display": "Example patient"},
    "date": "2026-01-15T09:30:00Z",
    "location": {"type": "Location", "display": "Ward 3"},
    "seriousness": {"text": "Non-serious"},
    "severity": {
        "coding": [
            {
                "system": "http://terminology.hl7.org/CodeSystem/adverse-event-severity",
                "code": "mild",
            }
        ]
    },
    "recorder": {"type": "Practitioner", "display": "Example nurse"},
    "suspectEntity": [
        {"instance": {"type": "Medication", "display": "Example antibiotic"}}
    ],
}

_PATCH_EXAMPLE = {"actuality": "potential"}


class AdverseEventCreateSchema(AdverseEvent):
    "POST body - a FHIR R4 AdverseEvent resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class AdverseEventPatchSchema(AdverseEventPatch):
    "PATCH body - a partial FHIR R4 AdverseEvent (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
