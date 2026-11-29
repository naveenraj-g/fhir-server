"""Shared helpers and payloads for ClaimResponse integration tests.

Request bodies are genuine FHIR R4 JSON (camelCase, nested datatypes), and every response is
FHIR R4 too."""

from tests.integration.claim.support import claim_body, create_claim
from tests.integration.coverage.support import coverage_body, create_coverage
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "RESPONSE_IDS",
    "claim_body",
    "claim_response_body",
    "concept",
    "coverage_body",
    "create_claim",
    "create_coverage",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_response",
    "full_body",
]

BASE = "/api/fhir/v1/claim-responses"
API = "/api/fhir/v1"

RESPONSE_IDS = "https://fhir-server.dev/fhir/identifier-system/claim"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
ELSEWHERE = "https://other.example.org/fhir"


def concept(system: str, code: str) -> dict:
    return {"coding": [{"system": system, "code": code}]}


def claim_response_body(**extra) -> dict:
    """A valid minimal ClaimResponse: R4 requires `status`, `type`, `use`, `patient`,
    `created`, `insurer` and `outcome`."""
    return {
        "resourceType": "ClaimResponse",
        "status": "active",
        "type": concept("urn:type", "professional"),
        "use": "claim",
        "patient": {"reference": f"{ELSEWHERE}/Patient/1"},
        "created": "2026-01-20",
        "insurer": {"display": "Example insurer"},
        "outcome": "complete",
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element (one choice of each [x]), including the ones no search parameter reads;
    they must round-trip. `ids` maps patient / practitioner / organization / location / claim /
    coverage / previous (an earlier claim response) to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    patient = ref("patient", "Patient")
    practitioner = ref("practitioner", "Practitioner")
    organization = ref("organization", "Organization")
    money = {"value": 100, "currency": "INR"}
    adjudication = [
        {
            "category": concept("urn:a", "benefit"),
            "reason": concept("urn:a", "r"),
            "amount": money,
            "value": 1,
        }
    ]
    line = {
        "productOrService": {"text": "Added"},
        "modifier": [concept("urn:m", "1")],
        "quantity": {"value": 1},
        "unitPrice": money,
        "factor": 1,
        "net": money,
        "noteNumber": [1],
        "adjudication": adjudication,
    }
    return claim_response_body(
        identifier=[
            {
                "system": RESPONSE_IDS,
                "value": "RESP-1",
                "type": concept(V2_0203, "FILL"),
            }
        ],
        subType=concept("urn:sub", "x"),
        patient=patient,
        insurer=organization,
        requestor=practitioner,
        request=ref("claim", "Claim"),
        disposition="Claim settled",
        preAuthRef="PA-1",
        preAuthPeriod={"start": "2026-01-01"},
        payeeType=concept("urn:payee", "provider"),
        item=[
            {
                "itemSequence": 1,
                "noteNumber": [1],
                "adjudication": adjudication,
                "detail": [
                    {
                        "detailSequence": 1,
                        "noteNumber": [1],
                        "adjudication": adjudication,
                        "subDetail": [
                            {
                                "subDetailSequence": 1,
                                "noteNumber": [1],
                                "adjudication": adjudication,
                            }
                        ],
                    }
                ],
            }
        ],
        addItem=[
            {
                **line,
                "programCode": [concept("urn:p", "1")],
                "itemSequence": [1],
                "detailSequence": [1],
                "subdetailSequence": [1],
                "provider": [practitioner],
                "servicedDate": "2026-01-15",
                "locationReference": ref("location", "Location"),
                "bodySite": concept("urn:b", "1"),
                "subSite": [concept("urn:b", "2")],
                "detail": [{**line, "subDetail": [line]}],
            }
        ],
        adjudication=adjudication,
        total=[{"category": concept("urn:a", "benefit"), "amount": money}],
        payment={
            "type": concept("urn:pay", "complete"),
            "adjustment": money,
            "adjustmentReason": concept("urn:pay", "r"),
            "date": "2026-02-01",
            "amount": money,
            "identifier": {"value": "NEFT-1"},
        },
        fundsReserve=concept("urn:f", "none"),
        formCode=concept("urn:form", "1"),
        form={"contentType": "application/pdf", "title": "EOB"},
        processNote=[{"number": 1, "type": "display", "text": "Paid in full."}],
        communicationRequest=[{"display": "Send documents"}],
        insurance=[
            {
                "sequence": 1,
                "focal": True,
                "coverage": ref("coverage", "Coverage"),
                "businessArrangement": "BA",
                "claimResponse": ref("previous", "ClaimResponse"),
            }
        ],
        error=[
            {
                "itemSequence": 1,
                "detailSequence": 1,
                "subDetailSequence": 1,
                "code": concept("urn:e", "a001"),
            }
        ],
    )


async def create_response(client, body: dict) -> int:
    """Create a claim response and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
