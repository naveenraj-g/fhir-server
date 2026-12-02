"""Shared helpers and payloads for Basic integration tests.

Request bodies are genuine FHIR R4 Basic JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "CODE_SYSTEM",
    "IDENTIFIER_SYSTEM",
    "basic_body",
    "code",
    "create_basic",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_targets",
    "full_body",
]

BASE = "/api/fhir/v1/basics"
API = "/api/fhir/v1"
CODE_SYSTEM = "http://terminology.hl7.org/CodeSystem/basic-resource-type"
IDENTIFIER_SYSTEM = "https://fhir-server.dev/fhir/identifier-system/basic"


def code(value: str = "referral", display: str | None = None) -> dict:
    """A CodeableConcept from the HL7 basic-resource-type code system."""
    coding = {"system": CODE_SYSTEM, "code": value}
    if display:
        coding["display"] = display
    return {"coding": [coding]}


def basic_body(**extra) -> dict:
    """A valid minimal Basic: R4 requires only `code`."""
    return {"resourceType": "Basic", "code": code(), **extra}


def full_body(ids: dict) -> dict:
    """Every R4 element. `ids` maps practitioner / organization / patient to public ids."""
    return basic_body(
        identifier=[
            {"system": IDENTIFIER_SYSTEM, "value": "B-1"},
            {"system": IDENTIFIER_SYSTEM, "value": "B-2"},
        ],
        code=code("referral", "Referral"),
        subject={"reference": f"Patient/{ids['patient']}"},
        created="2026-01-16",
        author={"reference": f"Practitioner/{ids['practitioner']}"},
    )


async def create_basic(client, body: dict) -> int:
    """Create a basic and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_targets(client) -> dict:
    """One real record of everything a Basic can point at."""
    return {
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "patient": await create_patient(client),
    }
