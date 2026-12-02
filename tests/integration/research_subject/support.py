"""Shared helpers and payloads for ResearchSubject integration tests.

Request bodies are genuine FHIR R4 ResearchSubject JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import create_practitioner
from tests.integration.research_study.support import create_study, study_body

__all__ = [
    "API",
    "BASE",
    "SUBJECT_IDS",
    "create_patient",
    "create_practitioner",
    "create_study",
    "create_subject",
    "full_body",
    "study_body",
    "subject_body",
]

BASE = "/api/fhir/v1/research-subjects"
API = "/api/fhir/v1"

SUBJECT_IDS = "https://fhir-server.dev/fhir/identifier-system/research-subject"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
ELSEWHERE = "https://other.fhir-server.dev/fhir"


def subject_body(**extra) -> dict:
    """A valid minimal ResearchSubject: R4 requires `status`, `study` and `individual`. The
    default study and individual are absolute URLs (not existence-checked)."""
    return {
        "resourceType": "ResearchSubject",
        "status": "on-study",
        "study": {"reference": f"{ELSEWHERE}/ResearchStudy/1"},
        "individual": {"reference": f"{ELSEWHERE}/Patient/1"},
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps study / patient to public ids."""
    return subject_body(
        identifier=[
            {
                "system": SUBJECT_IDS,
                "value": "SUBJ-1",
                "type": {"coding": [{"system": V2_0203, "code": "PLAC"}]},
            }
        ],
        period={"start": "2026-02-01", "end": "2026-12-31"},
        study={"reference": f"ResearchStudy/{ids['study']}"},
        individual={"reference": f"Patient/{ids['patient']}"},
        assignedArm="Treatment",
        actualArm="Placebo",
        consent={"display": "Informed consent 2026"},
    )


async def create_subject(client, body: dict) -> int:
    """Create a research subject and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
