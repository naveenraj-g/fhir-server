"""Shared helpers and payloads for ResearchStudy integration tests.

Request bodies are genuine FHIR R4 ResearchStudy JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.location.support import create_location
from tests.integration.patient.support import create_patient
from tests.integration.plan_definition.support import (
    create_plan_definition,
    plan_definition_body,
)
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "STUDY_IDS",
    "concept",
    "create_location",
    "create_organization",
    "create_patient",
    "create_plan_definition",
    "create_practitioner",
    "create_study",
    "create_targets",
    "full_body",
    "plan_definition_body",
    "study_body",
]

BASE = "/api/fhir/v1/research-studies"
API = "/api/fhir/v1"

STUDY_IDS = "https://fhir-server.dev/fhir/identifier-system/research-study"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"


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


def study_body(**extra) -> dict:
    """A valid minimal ResearchStudy: R4 requires only `status`."""
    return {"resourceType": "ResearchStudy", "status": "active", **extra}


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps organization / practitioner / location / protocol / study / group to public
    ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return study_body(
        identifier=[
            {
                "system": STUDY_IDS,
                "value": "RS-1",
                "type": concept(V2_0203, "PLAC"),
            }
        ],
        title="Statin outcomes",
        protocol=[ref("protocol", "PlanDefinition")],
        partOf=[ref("study", "ResearchStudy")],
        primaryPurposeType=concept("urn:purpose", "treatment"),
        phase=concept("urn:phase", "phase-3"),
        category=[concept("urn:study-category", "interventional")],
        focus=[concept("urn:focus", "statin")],
        condition=[concept("urn:cond", "cvd")],
        contact=[{"name": "Study desk"}],
        relatedArtifact=[{"type": "citation", "citation": "Trial paper"}],
        keyword=[concept("urn:study-keyword", "cardiology")],
        location=[concept("urn:iso:std:iso:3166", "IN")],
        description="Statin therapy outcomes",
        enrollment=[ref("group", "Group")],
        period={"start": "2026-01-01", "end": "2027-12-31"},
        sponsor=ref("organization", "Organization"),
        principalInvestigator=ref("practitioner", "Practitioner"),
        site=[ref("location", "Location")],
        reasonStopped=concept("urn:stopped", "accrual"),
        note=[{"text": "Interim review passed"}],
        arm=[
            {
                "name": "Treatment",
                "type": concept("urn:arm", "active"),
                "description": "d",
            }
        ],
        objective=[{"name": "Mortality", "type": concept("urn:obj", "primary")}],
    )


async def create_study(client, body: dict) -> int:
    """Create a research study and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_group(client) -> int:
    resp = await client.post(f"{API}/groups/", json={"type": "person", "actual": False})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


__all__.append("create_group")


async def create_targets(client) -> dict:
    """One real record of everything a ResearchStudy can point at."""
    return {
        "organization": await create_organization(client),
        "practitioner": await create_practitioner(client),
        "location": await create_location(client),
        "protocol": await create_plan_definition(client, plan_definition_body()),
        "study": await create_study(client, study_body()),
        "group": await create_group(client),
    }
