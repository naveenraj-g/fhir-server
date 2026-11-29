"""Shared helpers and payloads for List integration tests.

Request bodies are genuine FHIR R4 List JSON (camelCase, nested datatypes), and every response
is FHIR R4 too."""

from tests.integration.encounter.support import create_encounter, encounter_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "LIST_IDS",
    "LOINC",
    "concept",
    "create_encounter",
    "create_list",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "encounter_body",
    "full_body",
    "list_body",
]

BASE = "/api/fhir/v1/lists"
API = "/api/fhir/v1"

LIST_IDS = "https://fhir-server.dev/fhir/identifier-system/list"
LOINC = "http://loinc.org"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
EMPTY = "http://terminology.hl7.org/CodeSystem/list-empty-reason"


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


def list_body(**extra) -> dict:
    """A valid minimal List: R4 requires `status` and `mode`."""
    return {"resourceType": "List", "status": "current", "mode": "working", **extra}


def full_body(
    patient_id: int, encounter_id: int, practitioner_id: int, organization_id: int
) -> dict:
    """Every R4 element a non-empty list can carry (`emptyReason` is only for an empty one),
    including the ones no search parameter reads - they must round-trip."""
    patient = {"reference": f"Patient/{patient_id}"}
    practitioner = {"reference": f"Practitioner/{practitioner_id}"}
    return list_body(
        identifier=[
            {
                "system": LIST_IDS,
                "value": "LIST-1",
                "type": concept(V2_0203, "FILL"),
            }
        ],
        title="Current problems",
        code=concept(LOINC, "11450-4", "Problem list"),
        subject=patient,
        encounter={"reference": f"Encounter/{encounter_id}"},
        date="2026-01-15T10:00:00Z",
        source=practitioner,
        orderedBy={"text": "date"},
        note=[{"authorReference": practitioner, "text": "Reviewed."}],
        entry=[
            {
                "flag": {"text": "new"},
                "date": "2026-01-15",
                "item": patient,
            },
            {"item": {"reference": f"Organization/{organization_id}"}},
        ],
    )


async def create_list(client, body: dict) -> int:
    """Create a list and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
