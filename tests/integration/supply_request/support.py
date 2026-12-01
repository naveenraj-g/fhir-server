"""Shared helpers and payloads for SupplyRequest integration tests.

Request bodies are genuine FHIR R4 SupplyRequest JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.healthcare_service.support import create_healthcare_service
from tests.integration.location.support import create_location
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "SUPPLY_IDS",
    "concept",
    "create_healthcare_service",
    "create_location",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_supply",
    "full_body",
    "supply_body",
]

BASE = "/api/fhir/v1/supply-requests"
API = "/api/fhir/v1"

SUPPLY_IDS = "https://fhir-server.dev/fhir/identifier-system/supply-request"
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


def supply_body(**extra) -> dict:
    """A valid minimal SupplyRequest: R4 requires `item[x]` and `quantity`."""
    body = {
        "resourceType": "SupplyRequest",
        "quantity": {"value": 10, "unit": "box"},
        **extra,
    }
    if "itemReference" not in body:
        body.setdefault("itemCodeableConcept", concept("urn:item", "gauze"))
    return body


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps patient / practitioner / organization / location to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return supply_body(
        identifier=[
            {"system": SUPPLY_IDS, "value": "SR-1", "type": concept(V2_0203, "PLAC")}
        ],
        status="active",
        category=concept("urn:category", "central", "Central stock"),
        priority="urgent",
        parameter=[
            {"code": concept("urn:p", "size"), "valueQuantity": {"value": 10}},
            {"code": concept("urn:p", "sterile"), "valueBoolean": True},
        ],
        occurrencePeriod={"start": "2026-01-20", "end": "2026-01-25"},
        authoredOn="2026-01-15T09:30:00Z",
        requester=ref("practitioner", "Practitioner"),
        supplier=[ref("organization", "Organization")],
        reasonCode=[concept("urn:reason", "low-stock")],
        reasonReference=[{"display": "Stock count"}],
        deliverFrom=ref("organization", "Organization"),
        deliverTo=ref("location", "Location"),
    )


async def create_supply(client, body: dict) -> int:
    """Create a supply request and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
