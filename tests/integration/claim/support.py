"""Shared helpers and payloads for Claim integration tests.

Request bodies are genuine FHIR R4 Claim JSON (camelCase, nested datatypes), and every response
is FHIR R4 too."""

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
    "CLAIM_IDS",
    "ELSEWHERE",
    "claim_body",
    "concept",
    "coverage_body",
    "create_claim",
    "create_coverage",
    "create_device",
    "create_encounter",
    "create_location",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "encounter_body",
    "full_body",
]

BASE = "/api/fhir/v1/claims"
API = "/api/fhir/v1"

CLAIM_IDS = "https://fhir-server.dev/fhir/identifier-system/claim"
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


def claim_body(**extra) -> dict:
    """A valid minimal Claim: R4 requires `status`, `type`, `use`, `patient`, `created`,
    `provider`, `priority` and `insurance`."""
    return {
        "resourceType": "Claim",
        "status": "active",
        "type": concept("urn:type", "professional"),
        "use": "claim",
        "patient": {"reference": f"{ELSEWHERE}/Patient/1"},
        "created": "2026-01-16",
        "provider": {"display": "Example hospital"},
        "priority": concept("urn:priority", "normal", "Normal"),
        "insurance": [
            {"sequence": 1, "focal": True, "coverage": {"display": "Example cover"}}
        ],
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
    money = {"value": 100, "currency": "INR"}
    line = {
        "revenue": concept("urn:r", "1"),
        "category": concept("urn:c", "1"),
        "productOrService": {"text": "Consultation"},
        "modifier": [concept("urn:m", "1")],
        "programCode": [concept("urn:p", "1")],
        "quantity": {"value": 1},
        "unitPrice": money,
        "factor": 1,
        "net": money,
        "udi": [device],
    }
    return claim_body(
        identifier=[
            {"system": CLAIM_IDS, "value": "CLM-1", "type": concept(V2_0203, "PLAC")}
        ],
        subType=concept("urn:sub", "x"),
        patient=patient,
        billablePeriod={"start": "2026-01-15", "end": "2026-01-15"},
        enterer=practitioner,
        insurer=organization,
        provider=organization,
        fundsReserve=concept("urn:f", "none"),
        related=[
            {
                "claim": ref("claim", "Claim"),
                "relationship": concept("urn:rel", "prior"),
                "reference": {"value": "OLD-1"},
            }
        ],
        payee={"type": concept("urn:payee", "provider"), "party": practitioner},
        facility=location,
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
                "reason": concept("urn:si", "r"),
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
        insurance=[
            {
                "sequence": 1,
                "focal": True,
                "identifier": {"value": "POL-1"},
                "coverage": ref("coverage", "Coverage"),
                "businessArrangement": "BA",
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
        total=money,
    )


async def create_location(client, name: str = "Claim Clinic") -> int:
    resp = await client.post(f"{API}/locations/", json={"name": name})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_device(client) -> int:
    resp = await client.post(f"{API}/devices/", json={"status": "active"})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_claim(client, body: dict) -> int:
    """Create a claim and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
