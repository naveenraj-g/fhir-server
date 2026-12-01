"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.supply_delivery import (
    SupplyDelivery,
    SupplyDeliveryPatch,
)

_CREATE_EXAMPLE = {
    "resourceType": "SupplyDelivery",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/supply-delivery",
            "value": "SD-1",
        }
    ],
    "status": "completed",
    "patient": {"type": "Patient", "display": "Example patient"},
    "suppliedItem": {
        "quantity": {"value": 10, "unit": "packs"},
        "itemCodeableConcept": {"text": "Sterile gauze"},
    },
    "occurrenceDateTime": "2026-01-20T11:00:00Z",
    "supplier": {"type": "Organization", "display": "Example supplier"},
    "destination": {"type": "Location", "display": "Ward 3"},
    "receiver": [{"type": "Practitioner", "display": "Example nurse"}],
}

_PATCH_EXAMPLE = {"status": "entered-in-error"}


class SupplyDeliveryCreateSchema(SupplyDelivery):
    "POST body - a FHIR R4 SupplyDelivery resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class SupplyDeliveryPatchSchema(SupplyDeliveryPatch):
    "PATCH body - a partial FHIR R4 SupplyDelivery (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
