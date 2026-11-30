"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.payment_notice import PaymentNotice, PaymentNoticePatch

_CREATE_EXAMPLE = {
    "resourceType": "PaymentNotice",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/payment-notice",
            "value": "PAY-1",
        }
    ],
    "status": "active",
    "request": {"type": "Claim", "display": "Example claim"},
    "response": {"type": "ClaimResponse", "display": "Example claim response"},
    "created": "2026-01-15",
    "provider": {"type": "Organization", "display": "Example provider"},
    "payment": {"type": "PaymentReconciliation", "display": "Example reconciliation"},
    "paymentDate": "2026-01-14",
    "payee": {"type": "Organization", "display": "Example payee"},
    "recipient": {"type": "Organization", "display": "Example recipient"},
    "amount": {"value": 750.0, "currency": "INR"},
    "paymentStatus": {
        "coding": [
            {
                "system": "http://terminology.hl7.org/CodeSystem/paymentstatus",
                "code": "paid",
            }
        ]
    },
}

_PATCH_EXAMPLE = {"status": "cancelled"}


class PaymentNoticeCreateSchema(PaymentNotice):
    "POST body - a FHIR R4 PaymentNotice resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class PaymentNoticePatchSchema(PaymentNoticePatch):
    "PATCH body - a partial FHIR R4 PaymentNotice (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
