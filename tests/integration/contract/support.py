"""Shared helpers and payloads for Contract integration tests.

Request bodies are genuine FHIR R4 Contract JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.location.support import create_location
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "IDS",
    "contract_body",
    "create_contract",
    "create_location",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_targets",
    "full_body",
]

BASE = "/api/fhir/v1/contracts"
API = "/api/fhir/v1"

IDS = "https://fhir-server.dev/fhir/identifier-system/contract"
SIGNER_TYPE = {
    "system": "urn:iso-astm:E1762-95:2013",
    "code": "1.2.840.10065.1.12.1.1",
    "display": "Author's Signature",
}


def contract_body(**extra) -> dict:
    """A valid minimal Contract: R4 requires no top-level element."""
    return {"resourceType": "Contract", "status": "executable", **extra}


def signer(party: dict) -> dict:
    """A signer: R4 requires its `type`, `party` and at least one `signature`."""
    return {
        "type": SIGNER_TYPE,
        "party": party,
        "signature": [
            {
                "type": [SIGNER_TYPE],
                "when": "2026-01-15T10:00:00Z",
                "who": party,
            }
        ],
    }


def full_body(ids: dict) -> dict:
    """Every element a search parameter reads, plus several it does not; they must round-trip.
    `ids` maps practitioner / organization / location / patient to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return contract_body(
        identifier=[{"system": IDS, "value": "C-1"}],
        url="https://fhir-server.dev/contract/standard",
        version="1.0",
        instantiatesUri="https://fhir-server.dev/contract-definition",
        issued="2026-01-15T10:00:00Z",
        applies={"start": "2026-01-15", "end": "2027-01-14"},
        subject=[ref("patient", "Patient"), ref("organization", "Organization")],
        authority=[ref("organization", "Organization")],
        domain=[ref("location", "Location")],
        title="Service agreement",
        author=ref("practitioner", "Practitioner"),
        type={"text": "Service agreement"},
        term=[
            {
                "text": "The provider supplies the service.",
                "offer": {"text": "Service offer"},
            }
        ],
        signer=[
            signer(ref("patient", "Patient")),
            signer(ref("practitioner", "Practitioner")),
        ],
    )


async def create_contract(client, body: dict) -> int:
    """Create a contract and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_targets(client) -> dict:
    """One real record of everything a Contract can point at."""
    return {
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "location": await create_location(client),
        "patient": await create_patient(client),
    }
