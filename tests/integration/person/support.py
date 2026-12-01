"""Shared helpers and payloads for Person integration tests.

Request bodies are genuine FHIR R4 Person JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.appointment.support import create_organization
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import create_practitioner

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "PERSON_IDS",
    "create_organization",
    "create_patient",
    "create_person",
    "create_practitioner",
    "create_related_person",
    "full_body",
    "person_body",
]

BASE = "/api/fhir/v1/persons"
API = "/api/fhir/v1"

PERSON_IDS = "https://fhir-server.dev/fhir/identifier-system/person"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
ELSEWHERE = "https://other.example.org/fhir"


def person_body(**extra) -> dict:
    """A valid minimal Person: R4 requires no element."""
    return {"resourceType": "Person", **extra}


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps patient / practitioner / related / person / organization to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return person_body(
        identifier=[
            {
                "system": PERSON_IDS,
                "value": "P-1",
                "type": {"coding": [{"system": V2_0203, "code": "PN"}]},
            }
        ],
        name=[
            {
                "use": "official",
                "family": "Chalmers",
                "given": ["Peter", "James"],
                "prefix": ["Mr"],
            }
        ],
        telecom=[
            {"system": "phone", "value": "555-9988", "use": "mobile"},
            {"system": "email", "value": "peter@fhir-server.dev", "use": "work"},
        ],
        gender="male",
        birthDate="1974-12-25",
        address=[
            {
                "use": "home",
                "line": ["534 Erewhon St"],
                "city": "PleasantVille",
                "district": "Rainbow",
                "state": "Vic",
                "postalCode": "3999",
                "country": "AU",
            }
        ],
        photo={
            "contentType": "image/png",
            "url": "https://fhir-server.dev/images/peter.png",
        },
        managingOrganization=ref("organization", "Organization"),
        active=True,
        link=[
            {"target": ref("patient", "Patient"), "assurance": "level4"},
            {"target": ref("practitioner", "Practitioner"), "assurance": "level2"},
            {"target": ref("related", "RelatedPerson")},
            {"target": ref("person", "Person"), "assurance": "level1"},
        ],
    )


async def create_person(client, body: dict) -> int:
    """Create a person and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_related_person(client, patient_id: int) -> int:
    resp = await client.post(
        f"{API}/related-persons/",
        json={"patient": {"reference": f"Patient/{patient_id}"}},
    )
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_targets(client) -> dict:
    """One real record of everything a Person can point at."""
    patient = await create_patient(client)
    return {
        "patient": patient,
        "practitioner": await create_practitioner(client),
        "related": await create_related_person(client, patient),
        "person": await create_person(client, person_body()),
        "organization": await create_organization(client),
    }
