"""Shared helpers and payloads for PaymentReconciliation integration tests.

Request bodies are genuine FHIR R4 PaymentReconciliation JSON (camelCase, nested datatypes), and
every response is FHIR R4 too."""

from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)
from tests.integration.task.support import create_task, task_body

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "RECON_IDS",
    "concept",
    "create_organization",
    "create_practitioner",
    "create_reconciliation",
    "create_task",
    "full_body",
    "reconciliation_body",
    "task_body",
]

BASE = "/api/fhir/v1/payment-reconciliations"
API = "/api/fhir/v1"

RECON_IDS = "https://fhir-server.dev/fhir/identifier-system/payment-reconciliation"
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


def reconciliation_body(**extra) -> dict:
    """A valid minimal PaymentReconciliation: R4 requires `status`, `created`, `paymentDate`
    and `paymentAmount`."""
    return {
        "resourceType": "PaymentReconciliation",
        "status": "active",
        "created": "2026-02-01",
        "paymentDate": "2026-02-02",
        "paymentAmount": {"value": 750, "currency": "INR"},
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps task / organization / practitioner to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    organization = ref("organization", "Organization")
    money = {"value": 750, "currency": "INR"}
    return reconciliation_body(
        identifier=[
            {"system": RECON_IDS, "value": "RECON-1", "type": concept(V2_0203, "PLAC")}
        ],
        period={"start": "2026-01-01", "end": "2026-01-31"},
        paymentIssuer=organization,
        request=ref("task", "Task"),
        requestor=ref("practitioner", "Practitioner"),
        outcome="complete",
        disposition="Payment issued",
        paymentIdentifier={"system": "urn:pay", "value": "UTR-1"},
        detail=[
            {
                "identifier": {"value": "LINE-1"},
                "predecessor": {"value": "LINE-0"},
                "type": concept("urn:type", "payment"),
                "request": ref("task", "Task"),
                "submitter": organization,
                "response": organization,
                "date": "2026-01-20",
                "responsible": {"display": "Billing desk"},
                "payee": organization,
                "amount": money,
            }
        ],
        formCode=concept("urn:form", "std"),
        processNote=[{"type": "display", "text": "Paid in full"}],
    )


async def create_reconciliation(client, body: dict) -> int:
    """Create a payment reconciliation and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
