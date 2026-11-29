"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.audit_event import AuditEvent, AuditEventPatch

_CREATE_EXAMPLE = {
    "resourceType": "AuditEvent",
    "type": {
        "system": "http://terminology.hl7.org/CodeSystem/audit-event-type",
        "code": "rest",
        "display": "RESTful Operation",
    },
    "subtype": [
        {
            "system": "http://hl7.org/fhir/restful-interaction",
            "code": "read",
            "display": "read",
        }
    ],
    "action": "R",
    "recorded": "2026-01-15T10:00:00Z",
    "outcome": "0",
    "agent": [
        {
            "who": {"type": "Practitioner", "display": "Example practitioner"},
            "name": "Example practitioner",
            "requestor": True,
            "network": {"address": "192.0.2.10", "type": "2"},
        }
    ],
    "source": {
        "site": "Cloud",
        "observer": {"type": "Device", "display": "Example application server"},
    },
    "entity": [
        {
            "what": {"type": "Patient", "display": "Example patient"},
            "name": "Patient record",
        }
    ],
}


class AuditEventCreateSchema(AuditEvent):
    "POST body - a FHIR R4 AuditEvent resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class AuditEventPatchSchema(AuditEventPatch):
    "PATCH body - a partial FHIR R4 AuditEvent (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."
