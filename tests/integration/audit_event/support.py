"""Shared helpers and payloads for AuditEvent integration tests.

Request bodies are genuine FHIR R4 AuditEvent JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "TYPE",
    "audit_event_body",
    "create_audit_event",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "full_body",
]

BASE = "/api/fhir/v1/audit-events"
API = "/api/fhir/v1"

TYPE = "http://terminology.hl7.org/CodeSystem/audit-event-type"
ELSEWHERE = "https://other.example.org/fhir"


def audit_event_body(**extra) -> dict:
    """A valid minimal AuditEvent: R4 requires `type`, `recorded`, `agent` (each with
    `requestor`) and `source` (with `observer`)."""
    return {
        "resourceType": "AuditEvent",
        "type": {"system": TYPE, "code": "rest"},
        "recorded": "2026-01-15T10:00:00Z",
        "agent": [{"requestor": True}],
        "source": {"observer": {"display": "application server"}},
        **extra,
    }


def full_body(patient_id: int, practitioner_id: int, organization_id: int) -> dict:
    """Every R4 element, including the ones no search parameter reads (they must round-trip)."""
    practitioner = {"reference": f"Practitioner/{practitioner_id}"}
    coding = {"system": "urn:x", "code": "1"}
    concept = {"coding": [coding]}
    return audit_event_body(
        subtype=[{"system": "http://hl7.org/fhir/restful-interaction", "code": "read"}],
        action="R",
        period={"start": "2026-01-15T09:59:00Z", "end": "2026-01-15T10:00:00Z"},
        outcome="0",
        outcomeDesc="ok",
        purposeOfEvent=[concept],
        agent=[
            {
                "type": concept,
                "role": [concept],
                "who": practitioner,
                "altId": "A-1",
                "name": "Dr Example",
                "requestor": True,
                "location": {"display": "Ward"},
                "policy": ["https://fhir-server.dev/fhir/policy/access"],
                "media": coding,
                "network": {"address": "192.0.2.10", "type": "2"},
                "purposeOfUse": [concept],
            }
        ],
        source={
            "site": "Cloud",
            "observer": {"reference": f"Organization/{organization_id}"},
            "type": [coding],
        },
        entity=[
            {
                "what": {"reference": f"Patient/{patient_id}"},
                "type": coding,
                "role": coding,
                "lifecycle": coding,
                "securityLabel": [coding],
                "name": "Patient record",
                "description": "The record that was read",
                "detail": [
                    {"type": "note", "valueString": "x"},
                    {"type": "raw", "valueBase64Binary": "aGVsbG8="},
                ],
            },
            {"query": "aGVsbG8="},
        ],
    )


async def create_audit_event(client, body: dict) -> int:
    """Create an audit event and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
