"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.message_header import MessageHeader, MessageHeaderPatch

_CREATE_EXAMPLE = {
    "resourceType": "MessageHeader",
    "eventCoding": {
        "system": "http://terminology.hl7.org/CodeSystem/message-events",
        "code": "admin-notify",
    },
    "destination": [
        {"name": "Example receiver", "endpoint": "https://fhir-server.dev/receive"}
    ],
    "sender": {"type": "Organization", "display": "Example sender"},
    "source": {
        "name": "Example sender",
        "software": "fhir-server",
        "endpoint": "https://fhir-server.dev/send",
    },
    "focus": [{"type": "Patient", "display": "Example patient"}],
}

_PATCH_EXAMPLE = {"reason": {"text": "Admission"}}


class MessageHeaderCreateSchema(MessageHeader):
    "POST body - a FHIR R4 MessageHeader resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class MessageHeaderPatchSchema(MessageHeaderPatch):
    "PATCH body - a partial FHIR R4 MessageHeader (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
