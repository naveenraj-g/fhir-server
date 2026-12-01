"""Shared helpers and payloads for VisionPrescription integration tests.

Request bodies are genuine FHIR R4 VisionPrescription JSON (camelCase, nested datatypes), and
every response is FHIR R4 too."""

from tests.integration.care_plan.support import care_plan_body, create_care_plan
from tests.integration.encounter.support import create_encounter, encounter_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import create_practitioner

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "PRESCRIPTION_IDS",
    "care_plan_body",
    "concept",
    "create_care_plan",
    "create_encounter",
    "create_patient",
    "create_practitioner",
    "create_prescription",
    "encounter_body",
    "full_body",
    "prescription_body",
]

BASE = "/api/fhir/v1/vision-prescriptions"
API = "/api/fhir/v1"

PRESCRIPTION_IDS = "https://fhir-server.dev/fhir/identifier-system/vision-prescription"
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


def prescription_body(**extra) -> dict:
    """A valid minimal VisionPrescription: R4 requires `status`, `created`, `patient`,
    `dateWritten`, `prescriber` and one `lensSpecification`. The default patient and
    prescriber are absolute URLs (not existence-checked)."""
    return {
        "resourceType": "VisionPrescription",
        "status": "active",
        "created": "2026-01-15",
        "patient": {"reference": f"{ELSEWHERE}/Patient/1"},
        "dateWritten": "2026-01-15",
        "prescriber": {"reference": f"{ELSEWHERE}/Practitioner/1"},
        "lensSpecification": [
            {"product": concept("urn:product", "lens"), "eye": "right"}
        ],
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps patient / encounter / practitioner to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return prescription_body(
        identifier=[
            {
                "system": PRESCRIPTION_IDS,
                "value": "VP-1",
                "type": concept(V2_0203, "PLAC"),
            }
        ],
        patient=ref("patient", "Patient"),
        encounter=ref("encounter", "Encounter"),
        dateWritten="2026-01-15T09:30:00Z",
        prescriber=ref("practitioner", "Practitioner"),
        lensSpecification=[
            {
                "product": concept("urn:product", "contact"),
                "eye": "right",
                "sphere": -2.25,
                "cylinder": -0.5,
                "axis": 90,
                "prism": [{"amount": 0.5, "base": "down"}],
                "add": 1.5,
                "power": -2.0,
                "backCurve": 8.7,
                "diameter": 14.0,
                "duration": {"value": 1, "unit": "month"},
                "color": "clear",
                "brand": "Example",
                "note": [{"text": "Soft lens"}],
            },
            {
                "product": concept("urn:product", "contact"),
                "eye": "left",
                "sphere": -2.0,
            },
        ],
    )


async def create_prescription(client, body: dict) -> int:
    """Create a vision prescription and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
