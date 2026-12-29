"""Shared helpers and payloads for DeviceDefinition integration tests.

Request bodies are genuine FHIR R4 DeviceDefinition JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.practitioner_role.support import create_organization

__all__ = [
    "API",
    "BASE",
    "DEFINITION_IDS",
    "concept",
    "create_definition",
    "create_device",
    "create_organization",
    "definition_body",
    "full_body",
]

BASE = "/api/fhir/v1/device-definitions"
API = "/api/fhir/v1"

DEFINITION_IDS = "https://fhir-server.dev/fhir/identifier-system/device-definition"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"


def concept(system: str, code: str, display: str | None = None) -> dict:
    return {
        "coding": [
            {
                "system": system,
                "code": code,
                **({"display": display} if display else {}),
            }
        ]
    }


def definition_body(**extra) -> dict:
    """A valid minimal DeviceDefinition: R4 requires no top-level element."""
    return {"resourceType": "DeviceDefinition", **extra}


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps organization / parent to public ids."""
    organization = {"reference": f"Organization/{ids['organization']}"}
    return definition_body(
        identifier=[
            {
                "system": DEFINITION_IDS,
                "value": "DD-1",
                "type": concept(V2_0203, "PLAC"),
                "assigner": organization,
            }
        ],
        udiDeviceIdentifier=[
            {
                "deviceIdentifier": "00844588003288",
                "issuer": "urn:oid:1.3.160",
                "jurisdiction": "https://fhir-server.dev/fhir/jurisdiction/in",
            }
        ],
        manufacturerReference=organization,
        deviceName=[
            {"name": "Acme infusion pump", "type": "user-friendly-name"},
            {"name": "IP-200", "type": "model-name"},
        ],
        modelNumber="IP-200",
        type=concept(
            "https://fhir-server.dev/fhir/CodeSystem/device-kind",
            "705428008",
            "Infusion pump",
        ),
        specialization=[{"systemType": "ISO/IEEE 11073", "version": "1.0"}],
        version=["2.1", "2.2"],
        safety=[concept("urn:safety", "mr-safe")],
        shelfLifeStorage=[
            {
                "type": concept("urn:shelf", "unopened"),
                "period": {"value": 24, "unit": "months"},
            }
        ],
        physicalCharacteristics={
            "height": {"value": 12, "unit": "cm"},
            "color": ["white"],
        },
        languageCode=[concept("urn:lang", "en")],
        capability=[
            {
                "type": concept("urn:cap", "infusion"),
                "description": [concept("urn:cap", "volumetric")],
            }
        ],
        property=[
            {
                "type": concept("urn:prop", "max-flow"),
                "valueQuantity": [{"value": 1200, "unit": "mL/h"}],
                "valueCode": [concept("urn:prop", "continuous")],
            }
        ],
        owner=organization,
        contact=[{"system": "phone", "value": "+91 80 1234 5678"}],
        url="https://fhir-server.dev/fhir/device-definition/ip-200",
        onlineInformation="https://fhir-server.dev/docs/ip-200",
        note=[{"text": "Check the drip chamber before use."}],
        quantity={"value": 10, "unit": "each"},
        parentDevice={"reference": f"DeviceDefinition/{ids['parent']}"},
        material=[
            {
                "substance": concept("urn:mat", "latex"),
                "alternate": False,
                "allergenicIndicator": True,
            }
        ],
    )


async def create_device(client, **extra) -> int:
    resp = await client.post(f"{API}/devices/", json=extra)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_definition(client, body: dict) -> int:
    """Create a device definition and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
