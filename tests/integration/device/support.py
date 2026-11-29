"""Shared helpers and payloads for device integration tests.

Request bodies are genuine FHIR R4 Device JSON (camelCase, nested datatypes), and every response
is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_location,
    create_organization,
)

__all__ = [
    "API",
    "BASE",
    "DEVICE_IDS",
    "SCT",
    "create_device",
    "create_location",
    "create_organization",
    "create_patient",
    "device_body",
    "full_body",
]

BASE = "/api/fhir/v1/devices"
API = "/api/fhir/v1"

DEVICE_IDS = "https://fhir-server.dev/fhir/identifier-system/asset-tag"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
SCT = "http://snomed.info/sct"


def device_body(**extra) -> dict:
    """A valid minimal Device: R4 requires nothing."""
    return {"resourceType": "Device", **extra}


def full_body(patient_id: int, organization_id: int, location_id: int) -> dict:
    """Every R4 element, including the ones no search parameter reads (they must round-trip)."""
    return device_body(
        identifier=[
            {
                "system": DEVICE_IDS,
                "value": "PUMP-001",
                "type": {"coding": [{"system": V2_0203, "code": "FILL"}]},
                "assigner": {"reference": f"Organization/{organization_id}"},
            }
        ],
        definition={"reference": "DeviceDefinition/1"},
        udiCarrier=[
            {
                "deviceIdentifier": "00844588003288",
                "issuer": "https://fhir-server.dev/udi/gs1",
                "jurisdiction": "https://fhir-server.dev/udi/in",
                "carrierAIDC": "aGVsbG8=",
                "carrierHRF": "(01)00844588003288(17)281231",
                "entryType": "barcode",
            }
        ],
        status="active",
        statusReason=[{"text": "in service"}],
        distinctIdentifier="D-1",
        manufacturer="Acme Medical",
        manufactureDate="2026-01-15",
        expirationDate="2028-12-31",
        lotNumber="LOT42",
        serialNumber="SN-0001",
        deviceName=[{"name": "Ward pump", "type": "user-friendly-name"}],
        modelNumber="IP-200",
        partNumber="P-7",
        type={
            "coding": [{"system": SCT, "code": "430033006", "display": "Syringe pump"}],
            "text": "Infusion device",
        },
        specialization=[{"systemType": {"text": "network"}, "version": "1"}],
        version=[{"type": {"text": "firmware"}, "value": "2.1"}],
        property=[
            {
                "type": {"text": "flow rate"},
                "valueQuantity": [{"value": 5, "unit": "mL/h"}],
            }
        ],
        patient={"reference": f"Patient/{patient_id}"},
        owner={"reference": f"Organization/{organization_id}"},
        contact=[{"system": "phone", "value": "+91 44 0000 0000"}],
        location={"reference": f"Location/{location_id}"},
        url="https://fhir-server.dev/devices/pump-001",
        note=[{"text": "Serviced in May"}],
        safety=[{"text": "MR unsafe"}],
    )


async def create_device(client, body: dict) -> int:
    """Create a device and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
