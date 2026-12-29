"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.device_definition import (
    DeviceDefinition,
    DeviceDefinitionPatch,
)

_CREATE_EXAMPLE = {
    "resourceType": "DeviceDefinition",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/device-definition",
            "value": "DD-1",
        }
    ],
    "udiDeviceIdentifier": [
        {
            "deviceIdentifier": "00844588003288",
            "issuer": "urn:oid:1.3.160",
            "jurisdiction": "https://fhir-server.dev/fhir/jurisdiction/in",
        }
    ],
    "manufacturerString": "Acme Medical",
    "deviceName": [{"name": "Acme infusion pump", "type": "user-friendly-name"}],
    "modelNumber": "IP-200",
    "type": {"text": "Infusion pump"},
    "version": ["2.1"],
    "owner": {"type": "Organization", "display": "Example hospital"},
    "url": "https://fhir-server.dev/fhir/device-definition/ip-200",
    "capability": [{"type": {"text": "Volumetric infusion"}}],
    "property": [
        {
            "type": {"text": "Maximum flow rate"},
            "valueQuantity": [
                {
                    "value": 1200,
                    "unit": "mL/h",
                    "system": "http://unitsofmeasure.org",
                    "code": "mL/h",
                }
            ],
        }
    ],
}

_PATCH_EXAMPLE = {"modelNumber": "IP-200B"}


class DeviceDefinitionCreateSchema(DeviceDefinition):
    "POST body - a FHIR R4 DeviceDefinition resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class DeviceDefinitionPatchSchema(DeviceDefinitionPatch):
    "PATCH body - a partial FHIR R4 DeviceDefinition (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
