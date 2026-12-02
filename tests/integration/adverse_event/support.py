"""Shared helpers and payloads for AdverseEvent integration tests.

Request bodies are genuine FHIR R4 AdverseEvent JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.condition.support import condition_body, create_condition
from tests.integration.location.support import create_location
from tests.integration.medication.support import create_medication, medication_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import create_practitioner
from tests.integration.research_study.support import create_study, study_body
from tests.integration.substance.support import create_substance, substance_body

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "EVENT_IDS",
    "concept",
    "condition_body",
    "create_condition",
    "create_event",
    "create_location",
    "create_medication",
    "create_patient",
    "create_practitioner",
    "create_study",
    "create_substance",
    "event_body",
    "full_body",
    "medication_body",
    "study_body",
    "substance_body",
]

BASE = "/api/fhir/v1/adverse-events"
API = "/api/fhir/v1"

EVENT_IDS = "https://fhir-server.dev/fhir/identifier-system/adverse-event"
CATEGORY = "http://terminology.hl7.org/CodeSystem/adverse-event-category"
SERIOUSNESS = "http://terminology.hl7.org/CodeSystem/adverse-event-seriousness"
SEVERITY = "http://terminology.hl7.org/CodeSystem/adverse-event-severity"
OUTCOME = "http://terminology.hl7.org/CodeSystem/adverse-event-outcome"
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


def event_body(**extra) -> dict:
    """A valid minimal AdverseEvent: R4 requires `actuality` and `subject`. The default
    subject is an absolute URL (not existence-checked)."""
    return {
        "resourceType": "AdverseEvent",
        "actuality": "actual",
        "subject": {"reference": f"{ELSEWHERE}/Patient/1"},
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps patient / practitioner / location / condition / medication / study to public
    ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return event_body(
        identifier={"system": EVENT_IDS, "value": "AE-1"},
        category=[concept(CATEGORY, "product-use-error", "Product Use Error")],
        event=concept("urn:event", "rash"),
        subject=ref("patient", "Patient"),
        encounter={"display": "Ward round"},
        date="2026-01-15T09:30:00Z",
        detected="2026-01-15T10:00:00Z",
        recordedDate="2026-01-15T11:00:00Z",
        resultingCondition=[ref("condition", "Condition")],
        location=ref("location", "Location"),
        seriousness=concept(SERIOUSNESS, "Serious"),
        severity=concept(SEVERITY, "severe"),
        outcome=concept(OUTCOME, "recovering"),
        recorder=ref("practitioner", "Practitioner"),
        contributor=[ref("practitioner", "Practitioner")],
        suspectEntity=[
            {
                "instance": ref("medication", "Medication"),
                "causality": [
                    {
                        "assessment": concept("urn:assess", "probable"),
                        "productRelatedness": "Related",
                        "author": ref("practitioner", "Practitioner"),
                        "method": concept("urn:method", "checklist"),
                    }
                ],
            }
        ],
        subjectMedicalHistory=[ref("condition", "Condition")],
        referenceDocument=[{"display": "Incident report"}],
        study=[ref("study", "ResearchStudy")],
    )


async def create_event(client, body: dict) -> int:
    """Create an adverse event and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
