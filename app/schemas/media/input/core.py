"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.media import Media, MediaPatch

_CREATE_EXAMPLE = {
    "resourceType": "Media",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/media",
            "value": "MEDIA-1",
        }
    ],
    "status": "completed",
    "type": {
        "coding": [
            {
                "system": "http://terminology.hl7.org/CodeSystem/media-type",
                "code": "image",
            }
        ]
    },
    "modality": {"text": "Camera"},
    "view": {"text": "Anterior"},
    "subject": {"type": "Patient", "display": "Example patient"},
    "createdDateTime": "2026-01-15T09:30:00Z",
    "operator": {"type": "Practitioner", "display": "Example operator"},
    "bodySite": {"text": "Left forearm"},
    "height": 480,
    "width": 640,
    "content": {
        "title": "Forearm photo",
        "url": "https://fhir-server.dev/fhir/media/forearm.jpg",
    },
}

_PATCH_EXAMPLE = {"status": "entered-in-error"}


class MediaCreateSchema(Media):
    "POST body - a FHIR R4 Media resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class MediaPatchSchema(MediaPatch):
    "PATCH body - a partial FHIR R4 Media (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
