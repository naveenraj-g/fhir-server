"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.invoice import Invoice, InvoicePatch

_CREATE_EXAMPLE = {
    "resourceType": "Invoice",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/invoice",
            "value": "INV-1",
        }
    ],
    "status": "issued",
    "type": {"text": "Outpatient bill"},
    "subject": {"type": "Patient", "display": "Example patient"},
    "recipient": {"type": "Patient", "display": "Example patient"},
    "date": "2026-01-15T10:00:00Z",
    "participant": [
        {"actor": {"type": "Practitioner", "display": "Example practitioner"}}
    ],
    "issuer": {"type": "Organization", "display": "Example hospital"},
    "account": {"type": "Account", "display": "Outpatient account"},
    "lineItem": [
        {
            "sequence": 1,
            "chargeItemCodeableConcept": {"text": "Consultation"},
            "priceComponent": [
                {"type": "base", "amount": {"value": 750, "currency": "INR"}}
            ],
        }
    ],
    "totalNet": {"value": 750, "currency": "INR"},
    "totalGross": {"value": 750, "currency": "INR"},
    "paymentTerms": "Due on receipt",
}

_PATCH_EXAMPLE = {"status": "balanced"}


class InvoiceCreateSchema(Invoice):
    "POST body - a FHIR R4 Invoice resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class InvoicePatchSchema(InvoicePatch):
    "PATCH body - a partial FHIR R4 Invoice (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
