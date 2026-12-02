"""Shared helpers and payloads for MessageHeader integration tests.

Request bodies are genuine FHIR R4 MessageHeader JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "EVENTS",
    "create_device",
    "create_header",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_targets",
    "full_body",
    "header_body",
]

BASE = "/api/fhir/v1/message-headers"
API = "/api/fhir/v1"

EVENTS = "http://terminology.hl7.org/CodeSystem/message-events"
ELSEWHERE = "https://other.fhir-server.dev/fhir"


def header_body(**extra) -> dict:
    """A valid minimal MessageHeader: R4 requires `event[x]` and `source` (with its
    `endpoint`)."""
    return {
        "resourceType": "MessageHeader",
        "eventCoding": {"system": EVENTS, "code": "admin-notify"},
        "source": {"endpoint": "https://fhir-server.dev/send"},
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps practitioner / organization / device / patient to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return header_body(
        eventCoding={"system": EVENTS, "code": "diagnosticreport-provide"},
        destination=[
            {
                "name": "Lab receiver",
                "target": ref("device", "Device"),
                "endpoint": "https://fhir-server.dev/receive",
                "receiver": ref("organization", "Organization"),
            },
            {"name": "Archive", "endpoint": "https://fhir-server.dev/archive"},
        ],
        sender=ref("organization", "Organization"),
        enterer=ref("practitioner", "Practitioner"),
        author=ref("practitioner", "Practitioner"),
        source={
            "name": "Hospital system",
            "software": "fhir-server",
            "version": "1.0",
            "contact": {"system": "email", "value": "ops@fhir-server.dev"},
            "endpoint": "https://fhir-server.dev/send",
        },
        responsible=ref("organization", "Organization"),
        reason={"text": "Result ready"},
        response={"identifier": "msg-0001", "code": "ok"},
        focus=[ref("patient", "Patient")],
        definition="https://fhir-server.dev/fhir/MessageDefinition/results",
    )


async def create_header(client, body: dict) -> int:
    """Create a message header and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_device(client) -> int:
    resp = await client.post(f"{API}/devices/", json={"status": "active"})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_targets(client) -> dict:
    """One real record of everything a MessageHeader can point at."""
    return {
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "device": await create_device(client),
        "patient": await create_patient(client),
    }
