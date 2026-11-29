"""Shared helpers and payloads for CoverageEligibilityResponse integration tests.

Request bodies are genuine FHIR R4 JSON (camelCase, nested datatypes), and every response is
FHIR R4 too."""

from tests.integration.coverage.support import coverage_body, create_coverage
from tests.integration.coverage_eligibility_request.support import (
    create_request,
    request_body,
)
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "RESPONSE_IDS",
    "concept",
    "coverage_body",
    "create_coverage",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_request",
    "create_response",
    "full_body",
    "request_body",
    "response_body",
]

BASE = "/api/fhir/v1/coverage-eligibility-responses"
API = "/api/fhir/v1"

RESPONSE_IDS = "https://fhir-server.dev/fhir/identifier-system/eligibility"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
ELSEWHERE = "https://other.example.org/fhir"


def concept(system: str, code: str) -> dict:
    return {"coding": [{"system": system, "code": code}]}


def response_body(**extra) -> dict:
    """A valid minimal CoverageEligibilityResponse: R4 requires `status`, `purpose`, `patient`,
    `created`, `request`, `outcome` and `insurer`."""
    return {
        "resourceType": "CoverageEligibilityResponse",
        "status": "active",
        "purpose": ["validation"],
        "patient": {"reference": f"{ELSEWHERE}/Patient/1"},
        "created": "2026-01-16",
        "request": {"display": "Example eligibility request"},
        "outcome": "complete",
        "insurer": {"display": "Example insurer"},
        **extra,
    }


def full_body(
    patient_id: int,
    practitioner_id: int,
    organization_id: int,
    request_id: int,
    coverage_id: int,
) -> dict:
    """Every R4 element, including the ones no search parameter reads (they must round-trip)."""
    patient = {"reference": f"Patient/{patient_id}"}
    practitioner = {"reference": f"Practitioner/{practitioner_id}"}
    organization = {"reference": f"Organization/{organization_id}"}
    return response_body(
        identifier=[
            {
                "system": RESPONSE_IDS,
                "value": "RESP-1",
                "type": concept(V2_0203, "FILL"),
            }
        ],
        purpose=["auth-requirements", "benefits", "discovery", "validation"],
        patient=patient,
        servicedDate="2026-01-20",
        requestor=practitioner,
        request={"reference": f"CoverageEligibilityRequest/{request_id}"},
        disposition="Policy is in force",
        insurer=organization,
        insurance=[
            {
                "coverage": {"reference": f"Coverage/{coverage_id}"},
                "inforce": True,
                "benefitPeriod": {"start": "2026-01-01", "end": "2026-12-31"},
                "item": [
                    {
                        "category": concept("urn:c", "medical"),
                        "modifier": [concept("urn:m", "x")],
                        "provider": practitioner,
                        "excluded": False,
                        "name": "Outpatient",
                        "description": "Outpatient care",
                        "network": concept("urn:n", "in"),
                        "unit": concept("urn:u", "individual"),
                        "term": concept("urn:t", "annual"),
                        "benefit": [
                            {
                                "type": concept("urn:b", "benefit"),
                                "allowedMoney": {"value": 500, "currency": "INR"},
                                "usedMoney": {"value": 20, "currency": "INR"},
                            },
                            {
                                "type": concept("urn:b", "visit"),
                                "allowedUnsignedInt": 10,
                                "usedString": "none",
                            },
                        ],
                        "authorizationRequired": True,
                        "authorizationSupporting": [concept("urn:a", "image")],
                        "authorizationUrl": "https://fhir-server.dev/fhir/preauth",
                    }
                ],
            }
        ],
        preAuthRef="PA-1",
        form=concept("urn:f", "1"),
        error=[{"code": concept("urn:e", "a001")}],
    )


async def create_response(client, body: dict) -> int:
    """Create a response and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
