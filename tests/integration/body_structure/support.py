"""Shared helpers and payloads for BodyStructure integration tests.

Request bodies are genuine FHIR R4 BodyStructure JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import create_practitioner

__all__ = [
    "API",
    "BASE",
    "BODY_IDS",
    "ELSEWHERE",
    "SNOMED",
    "body_structure_body",
    "concept",
    "create_body_structure",
    "create_patient",
    "create_practitioner",
    "full_body",
]

BASE = "/api/fhir/v1/body-structures"
API = "/api/fhir/v1"

BODY_IDS = "https://fhir-server.dev/fhir/identifier-system/body-structure"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
SNOMED = "http://snomed.info/sct"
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


def body_structure_body(**extra) -> dict:
    """A valid minimal BodyStructure: R4 requires only `patient`. The default patient is an
    absolute URL (not existence-checked)."""
    return {
        "resourceType": "BodyStructure",
        "patient": {"reference": f"{ELSEWHERE}/Patient/1"},
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps patient / practitioner to public ids."""
    return body_structure_body(
        identifier=[
            {
                "system": BODY_IDS,
                "value": "BS-1",
                "type": concept(V2_0203, "PLAC"),
            }
        ],
        active=True,
        morphology=concept(SNOMED, "4147007", "Mass"),
        location=concept(SNOMED, "368209003", "Right upper arm"),
        locationQualifier=[concept(SNOMED, "261089000", "Inferior")],
        description="Mass below the shoulder",
        image=[
            {
                "contentType": "image/png",
                "url": "https://fhir-server.dev/images/mass.png",
                "title": "Photo",
            }
        ],
        patient={"reference": f"Patient/{ids['patient']}"},
        extension=[
            {
                "url": "https://fhir-server.dev/fhir/StructureDefinition/seen-by",
                "valueReference": {"reference": f"Practitioner/{ids['practitioner']}"},
            }
        ],
    )


async def create_body_structure(client, body: dict) -> int:
    """Create a body structure and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
