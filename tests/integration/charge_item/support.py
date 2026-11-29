"""Shared helpers and payloads for ChargeItem integration tests.

Request bodies are genuine FHIR R4 ChargeItem JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.account.support import account_body, create_account
from tests.integration.encounter.support import create_encounter, encounter_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "CHARGE_IDS",
    "ELSEWHERE",
    "account_body",
    "charge_item_body",
    "concept",
    "create_account",
    "create_charge_item",
    "create_encounter",
    "create_observation",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "encounter_body",
    "full_body",
]

BASE = "/api/fhir/v1/charge-items"
API = "/api/fhir/v1"

CHARGE_IDS = "https://fhir-server.dev/fhir/identifier-system/charge-item"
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


def charge_item_body(**extra) -> dict:
    """A valid minimal ChargeItem: R4 requires `status`, `code` and `subject`."""
    return {
        "resourceType": "ChargeItem",
        "status": "billable",
        "code": {"text": "Consultation"},
        "subject": {"reference": f"{ELSEWHERE}/Patient/1"},
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element (one choice of each [x]), including the ones no search parameter reads;
    they must round-trip. `ids` maps patient / practitioner / organization / encounter /
    account / observation / parent (another charge item) to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    patient = ref("patient", "Patient")
    practitioner = ref("practitioner", "Practitioner")
    organization = ref("organization", "Organization")
    return charge_item_body(
        identifier=[
            {"system": CHARGE_IDS, "value": "CI-1", "type": concept(V2_0203, "PLAC")}
        ],
        definitionUri=["https://fhir-server.dev/fhir/charge/consult"],
        definitionCanonical=["https://fhir-server.dev/fhir/ChargeItemDefinition/1"],
        partOf=[ref("parent", "ChargeItem")],
        code=concept("urn:code", "CONS", "Consultation"),
        subject=patient,
        context=ref("encounter", "Encounter"),
        occurrencePeriod={"start": "2026-01-15", "end": "2026-01-16"},
        performer=[{"function": concept("urn:fn", "primary"), "actor": practitioner}],
        performingOrganization=organization,
        requestingOrganization=organization,
        costCenter=organization,
        quantity={"value": 2, "unit": "visit", "system": "urn:u", "code": "v"},
        bodysite=[concept("urn:b", "1")],
        factorOverride=0.8,
        priceOverride={"value": 750, "currency": "INR"},
        overrideReason="Agreed tariff",
        enterer=practitioner,
        enteredDate="2026-01-15",
        reason=[concept("urn:r", "1")],
        service=[ref("observation", "Observation")],
        productCodeableConcept={"text": "Kit"},
        account=[ref("account", "Account")],
        note=[{"text": "Checked."}],
        supportingInformation=[patient],
    )


async def create_observation(client) -> int:
    resp = await client.post(
        f"{API}/observations/", json={"status": "final", "code": {"text": "rate"}}
    )
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_charge_item(client, body: dict) -> int:
    """Create a charge item and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
