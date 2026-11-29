"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.account import Account, AccountPatch

_CREATE_EXAMPLE = {
    "resourceType": "Account",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/account",
            "value": "ACC-1",
        }
    ],
    "status": "active",
    "type": {
        "coding": [
            {
                "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
                "code": "PBILLACCT",
                "display": "patient billing account",
            }
        ]
    },
    "name": "Inpatient account",
    "subject": [{"type": "Patient", "display": "Example patient"}],
    "servicePeriod": {"start": "2026-01-15", "end": "2026-01-20"},
    "coverage": [
        {"coverage": {"type": "Coverage", "display": "Example cover"}, "priority": 1}
    ],
    "owner": {"type": "Organization", "display": "Example hospital"},
    "description": "Charges for the January admission",
    "guarantor": [{"party": {"type": "Patient", "display": "Example patient"}}],
}

_PATCH_EXAMPLE = {
    "status": "inactive",
    "servicePeriod": {"start": "2026-01-15", "end": "2026-01-21"},
}


class AccountCreateSchema(Account):
    "POST body - a FHIR R4 Account resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class AccountPatchSchema(AccountPatch):
    "PATCH body - a partial FHIR R4 Account (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
