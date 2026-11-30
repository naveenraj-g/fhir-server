"""Shared helpers and payloads for PaymentNotice integration tests.

Request bodies are genuine FHIR R4 PaymentNotice JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.claim.support import claim_body, create_claim
from tests.integration.claim_response.support import (
    claim_response_body,
    create_response,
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
    "NOTICE_IDS",
    "claim_body",
    "claim_response_body",
    "concept",
    "create_claim",
    "create_notice",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_response",
    "full_body",
    "notice_body",
]

BASE = "/api/fhir/v1/payment-notices"
API = "/api/fhir/v1"

NOTICE_IDS = "https://fhir-server.dev/fhir/identifier-system/payment-notice"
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


def notice_body(**extra) -> dict:
    """A valid minimal PaymentNotice: R4 requires `status`, `created`, `payment`, `recipient`
    and `amount`."""
    return {
        "resourceType": "PaymentNotice",
        "status": "active",
        "created": "2026-01-16",
        "payment": {"display": "Example reconciliation"},
        "recipient": {"display": "Example recipient"},
        "amount": {"value": 750, "currency": "INR"},
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps claim / response / organization / practitioner to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return notice_body(
        identifier=[
            {"system": NOTICE_IDS, "value": "PAY-1", "type": concept(V2_0203, "PLAC")}
        ],
        request=ref("claim", "Claim"),
        response=ref("response", "ClaimResponse"),
        provider=ref("organization", "Organization"),
        paymentDate="2026-01-15",
        payee=ref("practitioner", "Practitioner"),
        recipient=ref("organization", "Organization"),
        paymentStatus=concept("urn:payment", "paid", "Paid"),
    )


async def create_notice(client, body: dict) -> int:
    """Create a payment notice and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
