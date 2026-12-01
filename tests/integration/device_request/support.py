"""Shared helpers and payloads for DeviceRequest integration tests.

Request bodies are genuine FHIR R4 DeviceRequest JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.care_plan.support import care_plan_body, create_care_plan
from tests.integration.encounter.support import create_encounter, encounter_body
from tests.integration.observation.support import create_observation, observation_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "REQUEST_IDS",
    "care_plan_body",
    "concept",
    "create_care_plan",
    "create_device",
    "create_encounter",
    "create_observation",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_request",
    "encounter_body",
    "full_body",
    "observation_body",
    "request_body",
]

BASE = "/api/fhir/v1/device-requests"
API = "/api/fhir/v1"

REQUEST_IDS = "https://fhir-server.dev/fhir/identifier-system/device-request"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
ELSEWHERE = "https://other.example.org/fhir"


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


def request_body(**extra) -> dict:
    """A valid minimal DeviceRequest: R4 requires `intent`, `code[x]` and `subject`. The
    default subject is an absolute URL (not existence-checked)."""
    body = {
        "resourceType": "DeviceRequest",
        "intent": "order",
        "codeCodeableConcept": {"text": "Wheelchair"},
        "subject": {"reference": f"{ELSEWHERE}/Patient/1"},
        **extra,
    }
    if "codeReference" in body:
        del body["codeCodeableConcept"]
    return body


def full_body(ids: dict) -> dict:
    """Every R4 element (one choice of each [x]), including the ones no search parameter reads;
    they must round-trip. `ids` maps patient / encounter / practitioner / organization /
    device / prior to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    practitioner = ref("practitioner", "Practitioner")
    return request_body(
        identifier=[
            {"system": REQUEST_IDS, "value": "DR-1", "type": concept(V2_0203, "PLAC")}
        ],
        instantiatesCanonical=[
            "https://fhir-server.dev/fhir/PlanDefinition/oxygen|1.0"
        ],
        instantiatesUri=["https://fhir-server.dev/protocols/oxygen"],
        basedOn=[ref("prior", "DeviceRequest")],
        priorRequest=[ref("prior", "DeviceRequest")],
        groupIdentifier={"system": "urn:requisition", "value": "RQ-1"},
        status="active",
        priority="urgent",
        parameter=[
            {
                "code": concept("urn:parameter", "flow"),
                "valueQuantity": {"value": 2, "unit": "L/min"},
            }
        ],
        subject=ref("patient", "Patient"),
        encounter=ref("encounter", "Encounter"),
        occurrencePeriod={"start": "2026-02-01", "end": "2026-03-01"},
        authoredOn="2026-01-15T09:30:00Z",
        requester=practitioner,
        performerType=concept("urn:role", "supplier"),
        performer=ref("organization", "Organization"),
        reasonCode=[concept("urn:reason", "hypoxaemia")],
        reasonReference=[{"display": "Low saturation"}],
        insurance=[{"display": "Example cover"}],
        supportingInfo=[ref("patient", "Patient")],
        note=[{"text": "Deliver to home"}],
        relevantHistory=[{"display": "Draft"}],
        codeReference=ref("device", "Device"),
    )


async def create_device(client) -> int:
    resp = await client.post(f"{API}/devices/", json={})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_request(client, body: dict) -> int:
    """Create a device request and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
