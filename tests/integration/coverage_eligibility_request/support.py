"""Shared helpers and payloads for CoverageEligibilityRequest integration tests.

Request bodies are genuine FHIR R4 JSON (camelCase, nested datatypes), and every response is
FHIR R4 too."""

from tests.integration.coverage.support import coverage_body, create_coverage
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "ELIGIBILITY_IDS",
    "ELSEWHERE",
    "concept",
    "coverage_body",
    "create_coverage",
    "create_location",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_request",
    "full_body",
    "request_body",
]

BASE = "/api/fhir/v1/coverage-eligibility-requests"
API = "/api/fhir/v1"

ELIGIBILITY_IDS = "https://fhir-server.dev/fhir/identifier-system/eligibility"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
ELSEWHERE = "https://other.example.org/fhir"


def concept(system: str, code: str) -> dict:
    return {"coding": [{"system": system, "code": code}]}


def request_body(**extra) -> dict:
    """A valid minimal CoverageEligibilityRequest: R4 requires `status`, `purpose`, `patient`,
    `created` and `insurer`."""
    return {
        "resourceType": "CoverageEligibilityRequest",
        "status": "active",
        "purpose": ["validation"],
        "patient": {"reference": f"{ELSEWHERE}/Patient/1"},
        "created": "2026-01-15",
        "insurer": {"display": "Example insurer"},
        **extra,
    }


def full_body(
    patient_id: int,
    practitioner_id: int,
    organization_id: int,
    location_id: int,
    coverage_id: int,
) -> dict:
    """Every R4 element, including the ones no search parameter reads (they must round-trip)."""
    patient = {"reference": f"Patient/{patient_id}"}
    practitioner = {"reference": f"Practitioner/{practitioner_id}"}
    organization = {"reference": f"Organization/{organization_id}"}
    location = {"reference": f"Location/{location_id}"}
    return request_body(
        identifier=[
            {
                "system": ELIGIBILITY_IDS,
                "value": "ELIG-1",
                "type": concept(V2_0203, "PLAC"),
            }
        ],
        priority=concept("urn:p", "normal"),
        purpose=["auth-requirements", "benefits", "discovery", "validation"],
        patient=patient,
        servicedPeriod={"start": "2026-01-20", "end": "2026-01-25"},
        enterer=practitioner,
        provider=organization,
        insurer=organization,
        facility=location,
        supportingInfo=[{"sequence": 1, "information": patient, "appliesToAll": True}],
        insurance=[
            {
                "focal": True,
                "coverage": {"reference": f"Coverage/{coverage_id}"},
                "businessArrangement": "BA-1",
            }
        ],
        item=[
            {
                "supportingInfoSequence": [1],
                "category": concept("urn:c", "medical"),
                "productOrService": concept("urn:s", "consult"),
                "modifier": [concept("urn:m", "x")],
                "provider": practitioner,
                "quantity": {"value": 1},
                "unitPrice": {"value": 100, "currency": "INR"},
                "facility": location,
                "diagnosis": [{"diagnosisCodeableConcept": concept("urn:d", "J45")}],
                "detail": [patient],
            }
        ],
    )


async def create_location(client, name: str = "Eligibility Clinic") -> int:
    resp = await client.post(f"{API}/locations/", json={"name": name})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_request(client, body: dict) -> int:
    """Create a request and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
