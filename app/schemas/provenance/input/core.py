"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.provenance import Provenance, ProvenancePatch

_CREATE_EXAMPLE = {
    "resourceType": "Provenance",
    "target": [{"type": "Patient", "display": "Example patient"}],
    "occurredDateTime": "2026-01-15T10:00:00Z",
    "recorded": "2026-01-15T10:05:00Z",
    "activity": {
        "coding": [
            {
                "system": "http://terminology.hl7.org/CodeSystem/v3-DataOperation",
                "code": "CREATE",
                "display": "create",
            }
        ]
    },
    "agent": [
        {
            "type": {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/provenance-participant-type",
                        "code": "author",
                        "display": "Author",
                    }
                ]
            },
            "who": {"type": "Practitioner", "display": "Example practitioner"},
        }
    ],
    "entity": [
        {
            "role": "source",
            "what": {"type": "DocumentReference", "display": "Referral letter"},
        }
    ],
}

_PATCH_EXAMPLE = {
    "recorded": "2026-01-16T09:00:00Z",
    "reason": [{"text": "Corrected the record"}],
}


class ProvenanceCreateSchema(Provenance):
    "POST body - a FHIR R4 Provenance resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class ProvenancePatchSchema(ProvenancePatch):
    "PATCH body - a partial FHIR R4 Provenance (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
