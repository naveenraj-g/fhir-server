"""Shared helpers and payloads for ExplanationOfBenefit integration tests.

Request bodies are genuine FHIR R4 ExplanationOfBenefit JSON (camelCase, nested datatypes), and
every response is FHIR R4 too."""

from tests.integration.claim.support import (
    claim_body,
    create_claim,
    create_device,
    create_location,
)
from tests.integration.coverage.support import coverage_body, create_coverage
from tests.integration.encounter.support import create_encounter, encounter_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "EOB_IDS",
    "claim_body",
    "concept",
    "coverage_body",
    "create_claim",
    "create_coverage",
    "create_device",
    "create_encounter",
    "create_eob",
    "create_location",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "encounter_body",
    "eob_body",
    "full_body",
    "money",
]

BASE = "/api/fhir/v1/explanation-of-benefits"
API = "/api/fhir/v1"

EOB_IDS = "https://fhir-server.dev/fhir/identifier-system/eob"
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


def eob_body(**extra) -> dict:
    """A valid minimal ExplanationOfBenefit: R4 requires `status`, `type`, `use`, `patient`,
    `created`, `insurer`, `provider`, `outcome` and `insurance`."""
    return {
        "resourceType": "ExplanationOfBenefit",
        "status": "active",
        "type": concept("urn:type", "professional"),
        "use": "claim",
        "patient": {"reference": f"{ELSEWHERE}/Patient/1"},
        "created": "2026-01-16",
        "insurer": {"display": "Example insurer"},
        "provider": {"display": "Example hospital"},
        "outcome": "complete",
        "insurance": [{"focal": True, "coverage": {"display": "Example cover"}}],
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element (one choice of each [x]), including the ones no search parameter reads;
    they must round-trip. `ids` maps patient / practitioner / organization / location /
    encounter / device / coverage / claim to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    patient = ref("patient", "Patient")
    practitioner = ref("practitioner", "Practitioner")
    organization = ref("organization", "Organization")
    location = ref("location", "Location")
    device = ref("device", "Device")
    claim = ref("claim", "Claim")
    amount = money(100)
    adjudication = [
        {
            "category": concept("urn:adj", "benefit"),
            "reason": concept("urn:adj", "ok"),
            "amount": amount,
            "value": 0.8,
        }
    ]
    product = {
        "productOrService": {"text": "Consultation"},
        "modifier": [concept("urn:m", "1")],
        "quantity": {"value": 1},
        "unitPrice": amount,
        "factor": 1,
        "net": amount,
        "noteNumber": [1],
        "adjudication": adjudication,
    }
    line = {
        **product,
        "revenue": concept("urn:r", "1"),
        "category": concept("urn:c", "1"),
        "programCode": [concept("urn:p", "1")],
        "udi": [device],
    }
    period = {"start": "2026-01-01", "end": "2026-12-31"}
    return eob_body(
        identifier=[
            {"system": EOB_IDS, "value": "EOB-1", "type": concept(V2_0203, "PLAC")}
        ],
        subType=concept("urn:sub", "x"),
        patient=patient,
        billablePeriod={"start": "2026-01-15", "end": "2026-01-15"},
        enterer=practitioner,
        insurer=organization,
        provider=organization,
        priority=concept("urn:priority", "normal"),
        fundsReserveRequested=concept("urn:f", "none"),
        fundsReserve=concept("urn:f", "none"),
        related=[
            {
                "claim": claim,
                "relationship": concept("urn:rel", "prior"),
                "reference": {"value": "OLD-1"},
            }
        ],
        originalPrescription={"display": "Earlier prescription"},
        payee={"type": concept("urn:payee", "provider"), "party": practitioner},
        referral={"display": "Referral letter"},
        facility=location,
        claim=claim,
        claimResponse={"display": "Insurer response"},
        disposition="Settled as per contract",
        preAuthRef=["PA-1"],
        preAuthRefPeriod=[period],
        careTeam=[
            {
                "sequence": 1,
                "provider": practitioner,
                "responsible": True,
                "role": concept("urn:role", "primary"),
                "qualification": concept("urn:q", "md"),
            }
        ],
        supportingInfo=[
            {
                "sequence": 1,
                "category": concept("urn:si", "info"),
                "code": concept("urn:si", "x"),
                "timingDate": "2026-01-15",
                "valueReference": patient,
                "reason": {"system": "urn:si", "code": "r"},
            }
        ],
        diagnosis=[
            {
                "sequence": 1,
                "diagnosisCodeableConcept": concept("urn:d", "J45"),
                "type": [concept("urn:dt", "principal")],
                "onAdmission": concept("urn:a", "y"),
                "packageCode": concept("urn:pk", "1"),
            }
        ],
        procedure=[
            {
                "sequence": 1,
                "type": [concept("urn:pt", "primary")],
                "date": "2026-01-15",
                "procedureCodeableConcept": concept("urn:pr", "1"),
                "udi": [device],
            }
        ],
        precedence=1,
        insurance=[
            {
                "focal": True,
                "coverage": ref("coverage", "Coverage"),
                "preAuthRef": ["PA-1"],
            }
        ],
        accident={
            "date": "2026-01-10",
            "type": concept("urn:acc", "x"),
            "locationReference": location,
        },
        item=[
            {
                **line,
                "sequence": 1,
                "careTeamSequence": [1],
                "diagnosisSequence": [1],
                "procedureSequence": [1],
                "informationSequence": [1],
                "servicedDate": "2026-01-15",
                "locationReference": location,
                "bodySite": concept("urn:b", "1"),
                "subSite": [concept("urn:b", "2")],
                "encounter": [ref("encounter", "Encounter")],
                "detail": [
                    {**line, "sequence": 1, "subDetail": [{**line, "sequence": 1}]}
                ],
            }
        ],
        addItem=[
            {
                **product,
                "itemSequence": [1],
                "detailSequence": [1],
                "subDetailSequence": [1],
                "provider": [practitioner],
                "programCode": [concept("urn:p", "1")],
                "servicedPeriod": period,
                "locationCodeableConcept": concept("urn:l", "1"),
                "bodySite": concept("urn:b", "1"),
                "subSite": [concept("urn:b", "2")],
                "detail": [{**product, "subDetail": [product]}],
            }
        ],
        adjudication=adjudication,
        total=[{"category": concept("urn:t", "submitted"), "amount": amount}],
        payment={
            "type": concept("urn:pay", "complete"),
            "adjustment": money(0),
            "adjustmentReason": concept("urn:pay", "none"),
            "date": "2026-01-20",
            "amount": amount,
            "identifier": {"value": "PAY-1"},
        },
        formCode=concept("urn:form", "1"),
        form={"contentType": "text/plain", "title": "Form"},
        processNote=[
            {
                "number": 1,
                "type": "display",
                "text": "Paid.",
                "language": concept("urn:lang", "en"),
            }
        ],
        benefitPeriod=period,
        benefitBalance=[
            {
                "category": concept("urn:bb", "medical"),
                "excluded": False,
                "name": "Medical",
                "description": "Medical benefit",
                "network": concept("urn:bb", "in"),
                "unit": concept("urn:bb", "individual"),
                "term": concept("urn:bb", "annual"),
                "financial": [
                    {
                        "type": concept("urn:bb", "benefit"),
                        "allowedMoney": money(1000),
                        "usedMoney": money(100),
                    }
                ],
            }
        ],
    )


async def create_eob(client, body: dict) -> int:
    """Create an explanation of benefit and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
