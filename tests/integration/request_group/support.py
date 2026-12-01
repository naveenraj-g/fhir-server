"""Shared helpers and payloads for RequestGroup integration tests.

Request bodies are genuine FHIR R4 RequestGroup JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.care_plan.support import care_plan_body, create_care_plan
from tests.integration.encounter.support import create_encounter, encounter_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import create_practitioner

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "GROUP_IDS",
    "care_plan_body",
    "concept",
    "create_care_plan",
    "create_encounter",
    "create_group",
    "create_patient",
    "create_practitioner",
    "encounter_body",
    "full_body",
    "group_body",
]

BASE = "/api/fhir/v1/request-groups"
API = "/api/fhir/v1"

GROUP_IDS = "https://fhir-server.dev/fhir/identifier-system/request-group"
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


def group_body(**extra) -> dict:
    """A valid minimal RequestGroup: R4 requires only `status` and `intent`."""
    return {
        "resourceType": "RequestGroup",
        "status": "active",
        "intent": "order",
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps patient / encounter / practitioner to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return group_body(
        identifier=[
            {"system": GROUP_IDS, "value": "RG-1", "type": concept(V2_0203, "PLAC")}
        ],
        instantiatesCanonical=[
            "https://fhir-server.dev/fhir/PlanDefinition/sepsis|1.0"
        ],
        instantiatesUri=["https://fhir-server.dev/protocols/sepsis"],
        basedOn=[{"display": "Admission plan"}],
        replaces=[{"display": "Earlier order set"}],
        groupIdentifier={"system": GROUP_IDS, "value": "G-1"},
        priority="urgent",
        code=concept("urn:set", "sepsis", "Sepsis order set"),
        subject=ref("patient", "Patient"),
        encounter=ref("encounter", "Encounter"),
        authoredOn="2026-01-15T09:30:00Z",
        author=ref("practitioner", "Practitioner"),
        reasonCode=[concept("urn:reason", "fever")],
        reasonReference=[{"display": "Raised lactate"}],
        note=[{"text": "Start within the hour"}],
        action=[
            {
                "prefix": "1",
                "title": "Cultures",
                "description": "Draw blood cultures",
                "textEquivalent": "Draw two sets of blood cultures",
                "priority": "stat",
                "code": [concept("urn:action", "culture")],
                "documentation": [{"type": "documentation", "display": "Guideline"}],
                "condition": [
                    {
                        "kind": "applicability",
                        "expression": {
                            "language": "text/fhirpath",
                            "expression": "true",
                        },
                    }
                ],
                "timingDateTime": "2026-01-15T10:00:00Z",
                "participant": [ref("practitioner", "Practitioner")],
                "type": concept("urn:type", "create"),
                "groupingBehavior": "logical-group",
                "selectionBehavior": "all",
                "requiredBehavior": "must",
                "precheckBehavior": "yes",
                "cardinalityBehavior": "single",
                "resource": {"display": "Blood culture request"},
            },
            {
                "id": "second",
                "title": "Antibiotics",
                "relatedAction": [
                    {
                        "actionId": "first",
                        "relationship": "after-end",
                        "offsetDuration": {"value": 1, "unit": "h"},
                    }
                ],
                "action": [
                    {
                        "title": "Nested step",
                        "participant": [ref("patient", "Patient")],
                    }
                ],
            },
        ],
    )


async def create_group(client, body: dict) -> int:
    """Create a request group and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
