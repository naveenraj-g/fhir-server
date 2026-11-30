"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.payment_reconciliation import (
    PaymentReconciliation,
    PaymentReconciliationPatch,
)

_CREATE_EXAMPLE = {
    "resourceType": "PaymentReconciliation",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/payment-reconciliation",
            "value": "RECON-1",
        }
    ],
    "status": "active",
    "period": {"start": "2026-01-01", "end": "2026-01-31"},
    "created": "2026-02-01",
    "paymentIssuer": {"type": "Organization", "display": "Example insurer"},
    "request": {"type": "Task", "display": "Example task"},
    "requestor": {"type": "Organization", "display": "Example provider"},
    "outcome": "complete",
    "disposition": "Payment issued",
    "paymentDate": "2026-02-02",
    "paymentAmount": {"value": 750.0, "currency": "INR"},
    "detail": [
        {
            "type": {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/payment-type",
                        "code": "payment",
                    }
                ]
            },
            "amount": {"value": 750.0, "currency": "INR"},
        }
    ],
}

_PATCH_EXAMPLE = {"status": "cancelled"}


class PaymentReconciliationCreateSchema(PaymentReconciliation):
    "POST body - a FHIR R4 PaymentReconciliation resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class PaymentReconciliationPatchSchema(PaymentReconciliationPatch):
    "PATCH body - a partial FHIR R4 PaymentReconciliation (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
