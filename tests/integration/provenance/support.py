"""Shared helpers and payloads for provenance integration tests.

Request bodies are genuine FHIR R4 Provenance JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_location,
    create_organization,
    create_practitioner,
)

__all__ = [
    "AGENT_TYPE",
    "API",
    "BASE",
    "ROLE",
    "SIGNATURE",
    "concept",
    "create_location",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_provenance",
    "full_body",
    "provenance_body",
]

BASE = "/api/fhir/v1/provenances"
API = "/api/fhir/v1"

AGENT_TYPE = "http://terminology.hl7.org/CodeSystem/provenance-participant-type"
ROLE = "http://terminology.hl7.org/CodeSystem/v3-RoleClass"
SIGNATURE = "urn:iso-astm:E1762-95:2013"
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


def provenance_body(target=None, who=None, **extra) -> dict:
    """A valid minimal Provenance: R4 requires `target`, `recorded` and `agent.who`. With none
    given the references are absolute URLs (not existence-checked)."""
    return {
        "resourceType": "Provenance",
        "target": target or [{"reference": f"{ELSEWHERE}/Patient/1"}],
        "recorded": "2026-01-15T10:05:00Z",
        "agent": [{"who": who or {"reference": f"{ELSEWHERE}/Practitioner/1"}}],
        **extra,
    }


def full_body(
    patient_id: int, practitioner_id: int, organization_id: int, location_id: int
) -> dict:
    """Every R4 element, including the ones no search parameter reads (they must round-trip)."""
    return {
        **provenance_body([{"reference": f"Patient/{patient_id}"}]),
        "occurredDateTime": "2026-01-15T10:00:00Z",
        "policy": ["https://fhir-server.dev/policy/1"],
        "location": {"reference": f"Location/{location_id}"},
        "reason": [{"text": "correction"}],
        "activity": {"text": "update"},
        "agent": [
            {
                "type": concept(AGENT_TYPE, "author", "Author"),
                "role": [concept(ROLE, "AGNT")],
                "who": {"reference": f"Practitioner/{practitioner_id}"},
                "onBehalfOf": {"reference": f"Organization/{organization_id}"},
            }
        ],
        "entity": [
            {
                "role": "source",
                "what": {"reference": f"Organization/{organization_id}"},
                "agent": [{"who": {"reference": f"Practitioner/{practitioner_id}"}}],
            }
        ],
        "signature": [
            {
                "type": [{"system": SIGNATURE, "code": "1.2.840.10065.1.12.1.1"}],
                "when": "2026-01-15T10:05:00Z",
                "who": {"reference": f"Practitioner/{practitioner_id}"},
                "data": "aGVsbG8=",
            }
        ],
    }


async def create_provenance(client, body: dict) -> int:
    """Create a provenance and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
