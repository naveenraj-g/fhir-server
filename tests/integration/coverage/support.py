"""Shared helpers and payloads for Coverage integration tests.

Request bodies are genuine FHIR R4 Coverage JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import create_organization

__all__ = [
    "API",
    "BASE",
    "CLASS",
    "COVERAGE_IDS",
    "ELSEWHERE",
    "concept",
    "coverage_body",
    "create_coverage",
    "create_organization",
    "create_patient",
    "create_related_person",
    "full_body",
]

BASE = "/api/fhir/v1/coverages"
API = "/api/fhir/v1"

COVERAGE_IDS = "https://fhir-server.dev/fhir/identifier-system/coverage"
CLASS = "http://terminology.hl7.org/CodeSystem/coverage-class"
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


def coverage_body(**extra) -> dict:
    """A valid minimal Coverage: R4 requires `status`, `beneficiary` and `payor`."""
    return {
        "resourceType": "Coverage",
        "status": "active",
        "beneficiary": {"reference": f"{ELSEWHERE}/Patient/1"},
        "payor": [{"display": "Example insurer"}],
        **extra,
    }


def full_body(patient_id: int, related_id: int, organization_id: int) -> dict:
    """Every R4 element, including the ones no search parameter reads (they must round-trip)."""
    patient = {"reference": f"Patient/{patient_id}"}
    organization = {"reference": f"Organization/{organization_id}"}
    return coverage_body(
        identifier=[
            {
                "system": COVERAGE_IDS,
                "value": "COV-1",
                "type": concept(V2_0203, "MB"),
            }
        ],
        type=concept("urn:t", "EHCPOL"),
        policyHolder=organization,
        subscriber={"reference": f"RelatedPerson/{related_id}"},
        subscriberId="SUB-1",
        beneficiary=patient,
        dependent="01",
        relationship=concept("urn:r", "child"),
        period={"start": "2026-01-01", "end": "2026-12-31"},
        payor=[organization, patient],
        **{
            "class": [
                {"type": concept(CLASS, "group"), "value": "CB135", "name": "Plan"}
            ]
        },
        order=1,
        network="Net",
        costToBeneficiary=[
            {
                "type": concept("urn:c", "gpvisit"),
                "valueMoney": {"value": 20, "currency": "INR"},
                "exception": [
                    {
                        "type": concept("urn:e", "retired"),
                        "period": {"start": "2026-02-01"},
                    }
                ],
            },
            {"valueQuantity": {"value": 10, "unit": "%"}},
        ],
        subrogation=False,
        contract=[{"reference": "CatalogEntry/1"}],
    )


async def create_related_person(client, patient_id: int) -> int:
    resp = await client.post(
        f"{API}/related-persons/",
        json={"patient": {"reference": f"Patient/{patient_id}"}},
    )
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_coverage(client, body: dict) -> int:
    """Create a coverage and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
