"""Shared helpers and payloads for Account integration tests.

Request bodies are genuine FHIR R4 Account JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.coverage.support import coverage_body, create_coverage
from tests.integration.encounter.support import create_encounter, encounter_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "ACCOUNT_IDS",
    "API",
    "BASE",
    "ELSEWHERE",
    "account_body",
    "concept",
    "coverage_body",
    "create_account",
    "create_coverage",
    "create_encounter",
    "create_location",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "encounter_body",
    "full_body",
]

BASE = "/api/fhir/v1/accounts"
API = "/api/fhir/v1"

ACCOUNT_IDS = "https://fhir-server.dev/fhir/identifier-system/account"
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


def account_body(**extra) -> dict:
    """A valid minimal Account: R4 requires `status`."""
    return {"resourceType": "Account", "status": "active", **extra}


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads (they must round-trip).
    `ids` maps patient / organization / location / coverage / parent (another account) to public
    ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    patient = ref("patient", "Patient")
    organization = ref("organization", "Organization")
    return account_body(
        identifier=[
            {"system": ACCOUNT_IDS, "value": "ACC-1", "type": concept(V2_0203, "AN")}
        ],
        type=concept("urn:type", "PBILLACCT", "patient billing account"),
        name="Inpatient account",
        subject=[patient, ref("location", "Location")],
        servicePeriod={"start": "2026-01-15", "end": "2026-01-20"},
        coverage=[{"coverage": ref("coverage", "Coverage"), "priority": 1}],
        owner=organization,
        description="Charges for the January admission",
        guarantor=[
            {"party": patient, "onHold": False, "period": {"start": "2026-01-15"}}
        ],
        partOf=ref("parent", "Account"),
    )


async def create_location(client, name: str = "Account Ward") -> int:
    resp = await client.post(f"{API}/locations/", json={"name": name})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_account(client, body: dict) -> int:
    """Create an account and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
