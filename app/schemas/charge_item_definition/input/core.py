"""Request schemas: the FHIR R5 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.charge_item_definition import (
    ChargeItemDefinition,
    ChargeItemDefinitionPatch,
)

_CREATE_EXAMPLE = {
    "resourceType": "ChargeItemDefinition",
    "url": "https://fhir-server.dev/fhir/ChargeItemDefinition/consultation",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/charge-item-definition",
            "value": "CID-1",
        }
    ],
    "version": "1.0",
    "name": "ConsultationTariff",
    "title": "Consultation tariff",
    "status": "active",
    "date": "2026-01-01",
    "publisher": "Example hospital",
    "description": "Base price of an outpatient consultation.",
    "code": {"text": "Consultation"},
    "instance": [{"type": "HealthcareService", "display": "Outpatient consultation"}],
    "applicability": [
        {
            "condition": {
                "description": "A charge item with a code",
                "language": "text/fhirpath",
                "expression": "%context.code.exists()",
            },
            "effectivePeriod": {"start": "2026-01-01"},
        }
    ],
    "propertyGroup": [
        {
            "priceComponent": [
                {"type": "base", "amount": {"value": 750, "currency": "INR"}}
            ]
        }
    ],
}

_PATCH_EXAMPLE = {"status": "retired"}


class ChargeItemDefinitionCreateSchema(ChargeItemDefinition):
    "POST body - a FHIR R5 ChargeItemDefinition resource. The body is validated as sent against base FHIR R5 and stored whole, so any valid R5 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class ChargeItemDefinitionPatchSchema(ChargeItemDefinitionPatch):
    "PATCH body - a partial FHIR R5 ChargeItemDefinition (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R5 and stored whole, so any valid R5 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
