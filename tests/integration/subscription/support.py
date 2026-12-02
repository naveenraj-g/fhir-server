"""Shared helpers and payloads for Subscription integration tests.

Request bodies are genuine FHIR R4 Subscription JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import create_practitioner

__all__ = [
    "API",
    "BASE",
    "ENDPOINT",
    "create_patient",
    "create_practitioner",
    "create_subscription",
    "full_body",
    "subscription_body",
]

BASE = "/api/fhir/v1/subscriptions"
API = "/api/fhir/v1"

ENDPOINT = "https://fhir-server.dev/hooks"


def subscription_body(**extra) -> dict:
    """A valid minimal Subscription: R4 requires `status`, `reason`, `criteria` and `channel`
    (with its `type`)."""
    return {
        "resourceType": "Subscription",
        "status": "requested",
        "reason": "Monitor observations",
        "criteria": "Observation?status=final",
        "channel": {"type": "rest-hook"},
        **extra,
    }


def full_body() -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip."""
    return subscription_body(
        status="active",
        contact=[
            {"system": "email", "value": "ops@fhir-server.dev", "use": "work"},
            {"system": "phone", "value": "555-9988"},
        ],
        end="2027-01-01T00:00:00Z",
        error="Last delivery failed",
        criteria="Observation?code=http://loinc.org|2339-0",
        channel={
            "type": "rest-hook",
            "endpoint": f"{ENDPOINT}/observations",
            "payload": "application/fhir+json",
            "header": ["X-Source: fhir-server"],
        },
    )


async def create_subscription(client, body: dict) -> int:
    """Create a subscription and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
