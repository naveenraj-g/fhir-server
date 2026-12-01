"""Shared helpers and payloads for DeviceUseStatement integration tests.

Request bodies are genuine FHIR R4 DeviceUseStatement JSON (camelCase, nested datatypes), and
every response is FHIR R4 too."""

from tests.integration.patient.support import create_patient

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "STATEMENT_IDS",
    "concept",
    "create_device",
    "create_group",
    "create_patient",
    "create_statement",
    "full_body",
    "statement_body",
]

BASE = "/api/fhir/v1/device-use-statements"
API = "/api/fhir/v1"

STATEMENT_IDS = "https://fhir-server.dev/fhir/identifier-system/device-use-statement"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
ELSEWHERE = "https://other.example.org/fhir"


def concept(system: str, code: str) -> dict:
    return {"coding": [{"system": system, "code": code}]}


def statement_body(**extra) -> dict:
    """A valid minimal DeviceUseStatement: R4 requires `status`, `subject` and `device`. The
    default references are absolute URLs (not existence-checked)."""
    return {
        "resourceType": "DeviceUseStatement",
        "status": "active",
        "subject": {"reference": f"{ELSEWHERE}/Patient/1"},
        "device": {"reference": f"{ELSEWHERE}/Device/1"},
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element (one choice of timing[x]), including the ones no search parameter
    reads; they must round-trip. `ids` maps patient / device to public ids."""
    patient = {"reference": f"Patient/{ids['patient']}"}
    return statement_body(
        identifier=[
            {
                "system": STATEMENT_IDS,
                "value": "DUS-1",
                "type": concept(V2_0203, "PLAC"),
            }
        ],
        basedOn=[{"display": "Fitting order"}],
        subject=patient,
        derivedFrom=[{"display": "Clinic note"}],
        timingPeriod={"start": "2026-01-15", "end": "2026-03-01"},
        recordedOn="2026-01-20T09:30:00Z",
        source=patient,
        device={"reference": f"Device/{ids['device']}"},
        reasonCode=[concept("urn:reason", "hearing-loss")],
        reasonReference=[{"display": "Audiogram"}],
        bodySite=concept("urn:site", "left-ear"),
        note=[{"text": "Worn daily"}],
    )


async def create_device(client) -> int:
    resp = await client.post(f"{API}/devices/", json={})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_group(client) -> int:
    resp = await client.post(f"{API}/groups/", json={"type": "person", "actual": True})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_statement(client, body: dict) -> int:
    """Create a device use statement and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
