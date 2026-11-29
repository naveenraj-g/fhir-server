"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.charge_item import ChargeItem, ChargeItemPatch

_CREATE_EXAMPLE = {
    "resourceType": "ChargeItem",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/charge-item",
            "value": "CI-1",
        }
    ],
    "status": "billable",
    "code": {"text": "Consultation"},
    "subject": {"type": "Patient", "display": "Example patient"},
    "context": {"type": "Encounter", "display": "Example encounter"},
    "occurrenceDateTime": "2026-01-15T10:00:00Z",
    "performer": [
        {"actor": {"type": "Practitioner", "display": "Example practitioner"}}
    ],
    "performingOrganization": {"type": "Organization", "display": "Example hospital"},
    "quantity": {"value": 1},
    "priceOverride": {"value": 750, "currency": "INR"},
    "overrideReason": "Agreed tariff",
    "enterer": {"type": "Practitioner", "display": "Example practitioner"},
    "enteredDate": "2026-01-15",
    "account": [{"type": "Account", "display": "Inpatient account"}],
}

_PATCH_EXAMPLE = {"status": "billed"}


class ChargeItemCreateSchema(ChargeItem):
    "POST body - a FHIR R4 ChargeItem resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class ChargeItemPatchSchema(ChargeItemPatch):
    "PATCH body - a partial FHIR R4 ChargeItem (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
