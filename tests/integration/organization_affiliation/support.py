"""Shared helpers and payloads for OrganizationAffiliation integration tests.

Request bodies are genuine FHIR R4 OrganizationAffiliation JSON (camelCase, nested datatypes),
and every response is FHIR R4 too."""

from tests.integration.endpoint.support import create_endpoint
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import create_practitioner

__all__ = [
    "AFFILIATION_IDS",
    "API",
    "BASE",
    "ELSEWHERE",
    "ROLE",
    "SNOMED",
    "affiliation_body",
    "concept",
    "create_affiliation",
    "create_endpoint",
    "create_healthcare_service",
    "create_location",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_targets",
    "full_body",
]

BASE = "/api/fhir/v1/organization-affiliations"
API = "/api/fhir/v1"

AFFILIATION_IDS = (
    "https://fhir-server.dev/fhir/identifier-system/organization-affiliation"
)
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
ROLE = "http://terminology.hl7.org/CodeSystem/organization-role"
SNOMED = "http://snomed.info/sct"
ELSEWHERE = "https://other.fhir-server.dev/fhir"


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


def affiliation_body(**extra) -> dict:
    """A valid minimal OrganizationAffiliation: R4 requires no element."""
    return {"resourceType": "OrganizationAffiliation", **extra}


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps primary / participating / network / location / service / endpoint to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return affiliation_body(
        identifier=[
            {
                "system": AFFILIATION_IDS,
                "value": "OA-1",
                "type": concept(V2_0203, "PLAC"),
            }
        ],
        active=True,
        period={"start": "2026-01-01", "end": "2026-12-31"},
        organization=ref("primary", "Organization"),
        participatingOrganization=ref("participating", "Organization"),
        network=[ref("network", "Organization")],
        code=[concept(ROLE, "provider", "Provider")],
        specialty=[concept(SNOMED, "394802001", "General medicine")],
        location=[ref("location", "Location")],
        healthcareService=[ref("service", "HealthcareService")],
        telecom=[
            {"system": "phone", "value": "555-9988", "use": "work"},
            {"system": "email", "value": "contact@fhir-server.dev"},
        ],
        endpoint=[ref("endpoint", "Endpoint")],
    )


async def create_affiliation(client, body: dict) -> int:
    """Create an organization affiliation and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_organization(client, name: str = "Affiliation Org") -> int:
    resp = await client.post(
        f"{API}/organizations/", json={"active": True, "name": name}
    )
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_location(client, name: str = "Affiliation Ward") -> int:
    resp = await client.post(f"{API}/locations/", json={"name": name})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_healthcare_service(client, name: str = "Affiliation Service") -> int:
    resp = await client.post(
        f"{API}/healthcare-services/", json={"active": True, "name": name}
    )
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_targets(client) -> dict:
    """One real record of everything an OrganizationAffiliation can point at."""
    return {
        "primary": await create_organization(client, "Primary Org"),
        "participating": await create_organization(client, "Participating Org"),
        "network": await create_organization(client, "Network Org"),
        "location": await create_location(client),
        "service": await create_healthcare_service(client),
        "endpoint": await create_endpoint(client),
    }
