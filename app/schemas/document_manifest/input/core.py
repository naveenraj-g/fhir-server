"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.document_manifest import (
    DocumentManifest,
    DocumentManifestPatch,
)

_CREATE_EXAMPLE = {
    "resourceType": "DocumentManifest",
    "status": "current",
    "type": {"text": "Discharge pack"},
    "subject": {"type": "Patient", "display": "Example patient"},
    "created": "2026-01-15T10:00:00Z",
    "author": [{"type": "Practitioner", "display": "Example practitioner"}],
    "recipient": [{"type": "Organization", "display": "Example clinic"}],
    "description": "Discharge documents for the example patient",
    "content": [{"type": "DocumentReference", "display": "Discharge summary"}],
}

_PATCH_EXAMPLE = {"description": "Discharge documents, reviewed"}


class DocumentManifestCreateSchema(DocumentManifest):
    "POST body - a FHIR R4 DocumentManifest resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class DocumentManifestPatchSchema(DocumentManifestPatch):
    "PATCH body - a partial FHIR R4 DocumentManifest (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
