"""Shared helpers and payloads for Invoice integration tests.

Request bodies are genuine FHIR R4 Invoice JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.account.support import account_body, create_account
from tests.integration.charge_item.support import charge_item_body, create_charge_item
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "INVOICE_IDS",
    "account_body",
    "charge_item_body",
    "concept",
    "create_account",
    "create_charge_item",
    "create_invoice",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "full_body",
    "invoice_body",
    "money",
]

BASE = "/api/fhir/v1/invoices"
API = "/api/fhir/v1"

INVOICE_IDS = "https://fhir-server.dev/fhir/identifier-system/invoice"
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


def money(value: float, currency: str = "INR") -> dict:
    return {"value": value, "currency": currency}


def invoice_body(**extra) -> dict:
    """A valid minimal Invoice: R4 requires only `status`."""
    return {"resourceType": "Invoice", "status": "issued", **extra}


def full_body(ids: dict) -> dict:
    """Every R4 element (one choice of each [x]), including the ones no search parameter reads;
    they must round-trip. `ids` maps patient / practitioner / organization / account /
    charge_item to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    patient = ref("patient", "Patient")
    practitioner = ref("practitioner", "Practitioner")
    organization = ref("organization", "Organization")
    component = {
        "type": "base",
        "code": concept("urn:pc", "base"),
        "factor": 1.0,
        "amount": money(750),
    }
    return invoice_body(
        identifier=[
            {
                "system": INVOICE_IDS,
                "value": "INV-1",
                "type": concept(V2_0203, "PLAC"),
            }
        ],
        cancelledReason="Not cancelled",
        type=concept("urn:type", "OP", "Outpatient bill"),
        subject=patient,
        recipient=patient,
        date="2026-01-15T10:00:00Z",
        participant=[{"role": concept("urn:role", "biller"), "actor": practitioner}],
        issuer=organization,
        account=ref("account", "Account"),
        lineItem=[
            {
                "sequence": 1,
                "chargeItemReference": ref("charge_item", "ChargeItem"),
                "priceComponent": [component],
            },
            {"sequence": 2, "chargeItemCodeableConcept": {"text": "Dressing"}},
        ],
        totalPriceComponent=[{"type": "tax", "amount": money(135)}],
        totalNet=money(750),
        totalGross=money(885),
        paymentTerms="Due on receipt",
        note=[{"text": "Checked."}],
    )


async def create_invoice(client, body: dict) -> int:
    """Create an invoice and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
