"""Shared helpers and payloads for SupplyDelivery integration tests.

Request bodies are genuine FHIR R4 SupplyDelivery JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.charge_item.support import charge_item_body, create_charge_item
from tests.integration.location.support import create_location
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)
from tests.integration.supply_request.support import create_supply, supply_body

__all__ = [
    "API",
    "BASE",
    "DELIVERY_IDS",
    "ELSEWHERE",
    "charge_item_body",
    "concept",
    "create_charge_item",
    "create_delivery",
    "create_location",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_supply",
    "delivery_body",
    "full_body",
    "supply_body",
]

BASE = "/api/fhir/v1/supply-deliveries"
API = "/api/fhir/v1"

DELIVERY_IDS = "https://fhir-server.dev/fhir/identifier-system/supply-delivery"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
SUPPLY_TYPE = "http://terminology.hl7.org/CodeSystem/supply-item-type"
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


def delivery_body(**extra) -> dict:
    """A valid minimal SupplyDelivery: R4 requires no element."""
    return {"resourceType": "SupplyDelivery", **extra}


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps patient / practitioner / organization / location to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return delivery_body(
        identifier=[
            {"system": DELIVERY_IDS, "value": "SD-1", "type": concept(V2_0203, "FILL")}
        ],
        basedOn=[{"display": "Ward stock request"}],
        partOf=[{"display": "Weekly delivery"}],
        status="completed",
        patient=ref("patient", "Patient"),
        type=concept(SUPPLY_TYPE, "device"),
        suppliedItem={
            "quantity": {"value": 10, "unit": "box"},
            "itemCodeableConcept": concept("urn:item", "gauze"),
        },
        occurrencePeriod={"start": "2026-01-20", "end": "2026-01-21"},
        supplier=ref("organization", "Organization"),
        destination=ref("location", "Location"),
        receiver=[ref("practitioner", "Practitioner")],
    )


async def create_delivery(client, body: dict) -> int:
    """Create a supply delivery and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
