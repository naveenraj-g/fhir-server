"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.composition import Composition, CompositionPatch

_CREATE_EXAMPLE = {
    "resourceType": "Composition",
    "identifier": {
        "system": "https://fhir-server.dev/fhir/identifier-system/composition",
        "value": "DOC-1",
    },
    "status": "final",
    "type": {
        "coding": [
            {
                "system": "http://loinc.org",
                "code": "18842-5",
                "display": "Discharge summary",
            }
        ]
    },
    "subject": {"type": "Patient", "display": "Example patient"},
    "encounter": {"type": "Encounter", "display": "Example encounter"},
    "date": "2026-01-15T10:00:00Z",
    "author": [{"type": "Practitioner", "display": "Example practitioner"}],
    "title": "Discharge summary",
    "confidentiality": "N",
    "attester": [
        {
            "mode": "legal",
            "time": "2026-01-15T11:00:00Z",
            "party": {"type": "Practitioner", "display": "Example practitioner"},
        }
    ],
    "custodian": {"type": "Organization", "display": "Example hospital"},
    "section": [
        {
            "title": "Reason for admission",
            "text": {
                "status": "generated",
                "div": '<div xmlns="http://www.w3.org/1999/xhtml">Admitted for '
                "observation.</div>",
            },
            "entry": [{"type": "Condition", "display": "Chest pain"}],
        }
    ],
}

_PATCH_EXAMPLE = {"status": "amended", "title": "Discharge summary (amended)"}


class CompositionCreateSchema(Composition):
    "POST body - a FHIR R4 Composition resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class CompositionPatchSchema(CompositionPatch):
    "PATCH body - a partial FHIR R4 Composition (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
