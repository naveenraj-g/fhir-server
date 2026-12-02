"""Shared helpers and payloads for Linkage integration tests.

Request bodies are genuine FHIR R4 Linkage JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "create_linkage",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_targets",
    "full_body",
    "item",
    "linkage_body",
]

BASE = "/api/fhir/v1/linkages"
API = "/api/fhir/v1"


def item(kind: str, resource: dict) -> dict:
    """One Linkage item: R4 requires its `type` and its `resource`."""
    return {"type": kind, "resource": resource}


def linkage_body(**extra) -> dict:
    """A valid minimal Linkage: R4 requires at least one `item`. The item is named by a logical
    identifier, so no other record has to exist."""
    return {
        "resourceType": "Linkage",
        "item": [
            item(
                "source",
                {"identifier": {"system": "urn:fhir-server:ids", "value": "ITEM-1"}},
            )
        ],
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element. `ids` maps practitioner / organization / patient to public ids."""
    return linkage_body(
        active=True,
        author={"reference": f"Practitioner/{ids['practitioner']}"},
        item=[
            item("source", {"reference": f"Patient/{ids['patient']}"}),
            item("alternate", {"reference": f"Organization/{ids['organization']}"}),
            item("historical", {"reference": f"Practitioner/{ids['practitioner']}"}),
        ],
    )


async def create_linkage(client, body: dict) -> int:
    """Create a linkage and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_targets(client) -> dict:
    """One real record of everything a Linkage can point at."""
    return {
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "patient": await create_patient(client),
    }
