"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.nutrition_order import (
    NutritionOrder,
    NutritionOrderPatch,
)

_CREATE_EXAMPLE = {
    "resourceType": "NutritionOrder",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/nutrition-order",
            "value": "NO-1",
        }
    ],
    "status": "active",
    "intent": "order",
    "patient": {"type": "Patient", "display": "Example patient"},
    "dateTime": "2026-01-15T09:30:00Z",
    "orderer": {"type": "Practitioner", "display": "Example dietitian"},
    "excludeFoodModifier": [{"text": "Peanuts"}],
    "oralDiet": {
        "type": [{"text": "Low sodium diet"}],
        "schedule": [{"repeat": {"frequency": 3, "period": 1, "periodUnit": "d"}}],
        "instruction": "No added salt",
    },
}

_PATCH_EXAMPLE = {"status": "completed"}


class NutritionOrderCreateSchema(NutritionOrder):
    "POST body - a FHIR R4 NutritionOrder resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class NutritionOrderPatchSchema(NutritionOrderPatch):
    "PATCH body - a partial FHIR R4 NutritionOrder (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
