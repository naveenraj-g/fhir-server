"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.research_study import ResearchStudy, ResearchStudyPatch

_CREATE_EXAMPLE = {
    "resourceType": "ResearchStudy",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/research-study",
            "value": "RS-1",
        }
    ],
    "title": "Statin outcomes in older adults",
    "status": "active",
    "category": [{"text": "Interventional"}],
    "focus": [{"text": "Statin therapy"}],
    "keyword": [{"text": "cardiology"}],
    "description": "A study of statin therapy outcomes",
    "period": {"start": "2026-01-01"},
    "sponsor": {"type": "Organization", "display": "Example sponsor"},
    "principalInvestigator": {
        "type": "Practitioner",
        "display": "Example investigator",
    },
    "arm": [{"name": "Treatment", "description": "Daily statin"}],
}

_PATCH_EXAMPLE = {"status": "completed"}


class ResearchStudyCreateSchema(ResearchStudy):
    "POST body - a FHIR R4 ResearchStudy resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class ResearchStudyPatchSchema(ResearchStudyPatch):
    "PATCH body - a partial FHIR R4 ResearchStudy (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
