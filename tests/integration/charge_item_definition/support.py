"""Shared helpers and payloads for ChargeItemDefinition integration tests.

ChargeItemDefinition is the one resource this server serves in FHIR R5 (app/fhir/versions.py):
request bodies are genuine FHIR R5 JSON (camelCase, nested datatypes), and so is every response.
"""

from tests.integration.practitioner_role.support import create_organization

__all__ = [
    "API",
    "BASE",
    "DEFINITION_IDS",
    "INSTANCE_ROUTES",
    "URL",
    "concept",
    "create_definition",
    "create_instance",
    "create_medication",
    "create_organization",
    "definition_body",
    "full_body",
]

BASE = "/api/fhir/v1/charge-item-definitions"
API = "/api/fhir/v1"

DEFINITION_IDS = "https://fhir-server.dev/fhir/identifier-system/charge-item-definition"
URL = "https://fhir-server.dev/fhir/ChargeItemDefinition"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"

# What `instance` can name that this server has a resource for -> (route, a minimal valid body).
# (DeviceDefinition is the seventh R5 target; this server has no such resource.)
INSTANCE_ROUTES = {
    "Medication": ("medications", {}),
    "Substance": ("substances", {"code": {"text": "Saline"}}),
    "Device": ("devices", {}),
    "ActivityDefinition": ("activity-definitions", {"status": "active"}),
    "PlanDefinition": ("plan-definitions", {"status": "active"}),
    "HealthcareService": (
        "healthcare-services",
        {"active": True, "name": "Outpatient consultation"},
    ),
}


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


def definition_body(**extra) -> dict:
    """A valid minimal ChargeItemDefinition: R5 requires only `status` (R4 also required
    `url`; it is kept here because most tests search by it)."""
    return {
        "resourceType": "ChargeItemDefinition",
        "url": f"{URL}/minimal",
        "status": "active",
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R5 element, including the ones no search parameter reads (they must round-trip).
    `ids` maps organization / medication to public ids."""
    organization = {"reference": f"Organization/{ids['organization']}"}
    condition = {
        "description": "d",
        "language": "text/fhirpath",
        "expression": "true",
    }
    price = {
        "type": "base",
        "code": concept("urn:pc", "base"),
        "factor": 1,
        "amount": {"value": 750, "currency": "INR"},
    }
    return definition_body(
        url=f"{URL}/consultation",
        identifier=[
            {
                "system": DEFINITION_IDS,
                "value": "CID-1",
                "type": concept(V2_0203, "FILL"),
                "assigner": organization,
            }
        ],
        version="1.0",
        versionAlgorithmString="semver",
        name="ConsultationTariff",
        title="Consultation tariff",
        derivedFromUri=["https://fhir-server.dev/fhir/tariff/base"],
        partOf=[f"{URL}/outpatient"],
        replaces=[f"{URL}/consultation-2025"],
        experimental=False,
        date="2026-01-01",
        publisher="Example hospital",
        contact=[{"name": "Billing desk"}],
        description="Base price of an outpatient consultation.",
        useContext=[
            {
                "code": {"system": "urn:uc", "code": "focus"},
                "valueCodeableConcept": concept("urn:v", "opd"),
            }
        ],
        jurisdiction=[concept("urn:iso:std:iso:3166", "IN")],
        purpose="So an outpatient consultation is priced the same everywhere.",
        copyright="(c)",
        copyrightLabel="Example hospital",
        approvalDate="2025-12-01",
        lastReviewDate="2025-12-15",
        code=concept("urn:code", "CONS"),
        instance=[{"reference": f"Medication/{ids['medication']}"}],
        applicability=[
            {
                "condition": condition,
                "effectivePeriod": {"start": "2026-01-01", "end": "2026-12-31"},
                "relatedArtifact": {
                    "type": "documentation",
                    "label": "Tariff circular",
                    "display": "Tariff circular 2026",
                    "resource": f"{URL}/circular-2026",
                },
            }
        ],
        propertyGroup=[
            {"applicability": [{"condition": condition}], "priceComponent": [price]}
        ],
    )


async def create_instance(client, resource_type: str) -> int:
    """Create a minimal resource of an `instance` target type and return its public id."""
    route, body = INSTANCE_ROUTES[resource_type]
    resp = await client.post(f"{API}/{route}/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_medication(client) -> int:
    return await create_instance(client, "Medication")


async def create_definition(client, body: dict) -> int:
    """Create a definition and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
