"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.substance import Substance, SubstancePatch

_CREATE_EXAMPLE = {
    "resourceType": "Substance",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/substance",
            "value": "SUB-1",
        }
    ],
    "status": "active",
    "category": [
        {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/substance-category",
                    "code": "drug",
                    "display": "Drug or Medicament",
                }
            ]
        }
    ],
    "code": {"text": "Normal saline 0.9%"},
    "description": "Sodium chloride solution for infusion",
    "instance": [
        {
            "identifier": {
                "system": "https://fhir-server.dev/fhir/identifier-system/container",
                "value": "BOX-7",
            },
            "expiry": "2028-12-31",
            "quantity": {
                "value": 500,
                "unit": "mL",
                "system": "http://unitsofmeasure.org",
                "code": "mL",
            },
        }
    ],
    "ingredient": [
        {"substanceCodeableConcept": {"text": "Sodium chloride"}},
        {"substanceReference": {"type": "Substance", "display": "Water for injection"}},
    ],
}

_PATCH_EXAMPLE = {"status": "inactive", "description": "Recalled batch"}


class SubstanceCreateSchema(Substance):
    "POST body - a FHIR R4 Substance resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class SubstancePatchSchema(SubstancePatch):
    "PATCH body - a partial FHIR R4 Substance (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
