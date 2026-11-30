"""Shared helpers and payloads for InsurancePlan integration tests.

Request bodies are genuine FHIR R4 InsurancePlan JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.claim.support import create_location
from tests.integration.endpoint.support import create_endpoint, create_organization

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "PLAN_IDS",
    "concept",
    "create_endpoint",
    "create_location",
    "create_organization",
    "create_plan",
    "full_body",
    "plan_body",
]

BASE = "/api/fhir/v1/insurance-plans"
API = "/api/fhir/v1"

PLAN_IDS = "https://fhir-server.dev/fhir/identifier-system/insurance-plan"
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


def plan_body(**extra) -> dict:
    """A valid minimal InsurancePlan: R4 requires no element (rule ipn-1, a name or an
    identifier, is the java validator's to enforce)."""
    return {"resourceType": "InsurancePlan", "name": "Basic Plan", **extra}


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps organization / location / endpoint to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    organization = ref("organization", "Organization")
    location = ref("location", "Location")
    money = {"value": 500, "currency": "INR"}
    return plan_body(
        identifier=[
            {"system": PLAN_IDS, "value": "PLAN-1", "type": concept(V2_0203, "PLAC")}
        ],
        status="active",
        type=[concept("urn:type", "medical", "Medical")],
        name="Gold Health Plan",
        alias=["Gold", "GHP"],
        period={"start": "2026-01-01", "end": "2026-12-31"},
        ownedBy=organization,
        administeredBy=organization,
        coverageArea=[location],
        contact=[
            {
                "purpose": concept("urn:purpose", "admin"),
                "name": {"family": "Kumar", "given": ["Asha"]},
                "telecom": [{"system": "phone", "value": "+914400000000"}],
                "address": {
                    "use": "work",
                    "text": "1 Main Street, Chennai",
                    "line": ["1 Main Street"],
                    "city": "Chennai",
                    "district": "Central",
                    "state": "Tamil Nadu",
                    "postalCode": "600001",
                    "country": "IN",
                },
            }
        ],
        endpoint=[ref("endpoint", "Endpoint")],
        network=[organization],
        coverage=[
            {
                "type": concept("urn:coverage", "medical"),
                "network": [organization],
                "benefit": [
                    {
                        "type": concept("urn:benefit", "consultation"),
                        "requirement": "Referral needed",
                        "limit": [
                            {
                                "value": {"value": 10, "unit": "visit"},
                                "code": concept("urn:limit", "visit"),
                            }
                        ],
                    }
                ],
            }
        ],
        plan=[
            {
                "identifier": [{"value": "VARIANT-1"}],
                "type": concept("urn:plan", "gold"),
                "coverageArea": [location],
                "network": [organization],
                "generalCost": [
                    {
                        "type": concept("urn:cost", "premium"),
                        "groupSize": 4,
                        "cost": money,
                        "comment": "Yearly",
                    }
                ],
                "specificCost": [
                    {
                        "category": concept("urn:category", "medical"),
                        "benefit": [
                            {
                                "type": concept("urn:benefit", "consultation"),
                                "cost": [
                                    {
                                        "type": concept("urn:cost", "copay"),
                                        "applicability": concept(
                                            "http://terminology.hl7.org/CodeSystem/applicability",
                                            "in-network",
                                        ),
                                        "qualifiers": [concept("urn:q", "1")],
                                        "value": {"value": 100, "unit": "INR"},
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ],
    )


async def create_plan(client, body: dict) -> int:
    """Create an insurance plan and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
