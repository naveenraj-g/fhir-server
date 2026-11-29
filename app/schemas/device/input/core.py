"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.device import Device, DevicePatch

_CREATE_EXAMPLE = {
    "resourceType": "Device",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/asset-tag",
            "value": "PUMP-001",
        }
    ],
    "udiCarrier": [
        {
            "deviceIdentifier": "00844588003288",
            "carrierHRF": "(01)00844588003288(17)281231(10)LOT42",
        }
    ],
    "status": "active",
    "manufacturer": "Acme Medical",
    "manufactureDate": "2026-01-15",
    "expirationDate": "2028-12-31",
    "lotNumber": "LOT42",
    "serialNumber": "SN-0001",
    "deviceName": [{"name": "Infusion pump IP-200", "type": "user-friendly-name"}],
    "modelNumber": "IP-200",
    "type": {"text": "Infusion pump"},
    "patient": {"type": "Patient", "display": "Example patient"},
    "owner": {"type": "Organization", "display": "Example hospital"},
    "location": {"type": "Location", "display": "Example ward"},
    "url": "https://fhir-server.dev/devices/pump-001",
}

_PATCH_EXAMPLE = {"status": "inactive", "note": [{"text": "Sent for servicing"}]}


class DeviceCreateSchema(Device):
    "POST body - a FHIR R4 Device resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class DevicePatchSchema(DevicePatch):
    "PATCH body - a partial FHIR R4 Device (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
