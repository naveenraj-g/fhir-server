"""Shared helpers and payloads for composition integration tests.

Request bodies are genuine FHIR R4 Composition JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.encounter.support import create_encounter, encounter_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "DOC_IDS",
    "LOINC",
    "composition_body",
    "concept",
    "create_composition",
    "create_encounter",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "encounter_body",
    "full_body",
    "narrative",
]

BASE = "/api/fhir/v1/compositions"
API = "/api/fhir/v1"

DOC_IDS = "https://fhir-server.dev/fhir/identifier-system/composition"
LOINC = "http://loinc.org"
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


def narrative(text: str) -> dict:
    return {
        "status": "generated",
        "div": f'<div xmlns="http://www.w3.org/1999/xhtml">{text}</div>',
    }


def composition_body(**extra) -> dict:
    """A valid minimal Composition: R4 requires `status`, `type`, `date`, `author` and
    `title`."""
    return {
        "resourceType": "Composition",
        "status": "final",
        "type": concept(LOINC, "18842-5", "Discharge summary"),
        "date": "2026-01-15T10:00:00Z",
        "author": [{"reference": f"{ELSEWHERE}/Practitioner/1"}],
        "title": "Discharge summary",
        **extra,
    }


def full_body(
    patient_id: int, encounter_id: int, practitioner_id: int, organization_id: int
) -> dict:
    """Every R4 element, including the ones no search parameter reads (they must round-trip),
    with a nested section."""
    patient = {"reference": f"Patient/{patient_id}"}
    practitioner = {"reference": f"Practitioner/{practitioner_id}"}
    organization = {"reference": f"Organization/{organization_id}"}
    return composition_body(
        identifier={
            "system": DOC_IDS,
            "value": "DOC-1",
            "type": concept(V2_0203, "FILL"),
        },
        category=[concept(LOINC, "11503-0", "Medical records")],
        subject=patient,
        encounter={"reference": f"Encounter/{encounter_id}"},
        author=[practitioner],
        confidentiality="N",
        attester=[
            {"mode": "legal", "time": "2026-01-15T11:00:00Z", "party": practitioner}
        ],
        custodian=organization,
        relatesTo=[
            {
                "code": "replaces",
                "targetIdentifier": {"system": DOC_IDS, "value": "DOC-0"},
            }
        ],
        event=[
            {
                "code": [concept("http://snomed.info/sct", "11429006")],
                "period": {"start": "2026-01-10", "end": "2026-01-15"},
                "detail": [patient],
            }
        ],
        section=[
            {
                "title": "Course",
                "code": concept(LOINC, "8648-8"),
                "author": [practitioner],
                "focus": patient,
                "text": narrative("Admitted and discharged."),
                "mode": "snapshot",
                "orderedBy": {"text": "date"},
                "entry": [patient],
                "section": [
                    {"title": "Plan", "entry": [organization]},
                    {"title": "None", "emptyReason": {"text": "nil"}},
                ],
            }
        ],
    )


async def create_composition(client, body: dict) -> int:
    """Create a composition and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
