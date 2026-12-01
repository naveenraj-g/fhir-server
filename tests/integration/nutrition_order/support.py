"""Shared helpers and payloads for NutritionOrder integration tests.

Request bodies are genuine FHIR R4 NutritionOrder JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.care_plan.support import care_plan_body, create_care_plan
from tests.integration.diagnostic_report.support import create_report, report_body
from tests.integration.encounter.support import create_encounter, encounter_body
from tests.integration.observation.support import create_observation, observation_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import create_practitioner

__all__ = [
    "API",
    "BASE",
    "ELSEWHERE",
    "ORDER_IDS",
    "care_plan_body",
    "concept",
    "create_care_plan",
    "create_encounter",
    "create_observation",
    "create_order",
    "create_patient",
    "create_practitioner",
    "create_report",
    "encounter_body",
    "full_body",
    "observation_body",
    "order_body",
    "report_body",
]

BASE = "/api/fhir/v1/nutrition-orders"
API = "/api/fhir/v1"

ORDER_IDS = "https://fhir-server.dev/fhir/identifier-system/nutrition-order"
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


def order_body(**extra) -> dict:
    """A valid minimal NutritionOrder: R4 requires `status`, `intent`, `patient` and
    `dateTime`. The default patient is an absolute URL (not existence-checked)."""
    return {
        "resourceType": "NutritionOrder",
        "status": "active",
        "intent": "order",
        "patient": {"reference": f"{ELSEWHERE}/Patient/1"},
        "dateTime": "2026-01-15",
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps patient / encounter / practitioner to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    quantity = {"value": 250, "unit": "mL"}
    schedule = {"repeat": {"frequency": 3, "period": 1, "periodUnit": "d"}}
    return order_body(
        identifier=[
            {"system": ORDER_IDS, "value": "NO-1", "type": concept(V2_0203, "PLAC")}
        ],
        instantiatesCanonical=["https://fhir-server.dev/fhir/PlanDefinition/diet|1.0"],
        instantiatesUri=["https://fhir-server.dev/protocols/diet"],
        instantiates=["https://fhir-server.dev/protocols/older"],
        patient=ref("patient", "Patient"),
        encounter=ref("encounter", "Encounter"),
        dateTime="2026-01-15T09:30:00Z",
        orderer=ref("practitioner", "Practitioner"),
        allergyIntolerance=[{"display": "Peanut allergy"}],
        foodPreferenceModifier=[concept("urn:diet", "vegetarian")],
        excludeFoodModifier=[concept("urn:food", "peanut")],
        oralDiet={
            "type": [concept("urn:diet", "low-sodium", "Low sodium diet")],
            "schedule": [schedule],
            "nutrient": [{"modifier": concept("urn:n", "sodium"), "amount": quantity}],
            "texture": [
                {
                    "modifier": concept("urn:t", "pureed"),
                    "foodType": concept("urn:f", "meat"),
                }
            ],
            "fluidConsistencyType": [concept("urn:fluid", "thin")],
            "instruction": "No added salt",
        },
        supplement=[
            {
                "type": concept("urn:supplement", "high-protein"),
                "productName": "Protein shake",
                "schedule": [schedule],
                "quantity": quantity,
                "instruction": "With breakfast",
            }
        ],
        enteralFormula={
            "baseFormulaType": concept("urn:formula", "standard"),
            "baseFormulaProductName": "Base formula",
            "additiveType": concept("urn:additive", "fibre"),
            "additiveProductName": "Fibre",
            "caloricDensity": {"value": 1, "unit": "kcal/mL"},
            "routeofAdministration": concept("urn:route", "NGT"),
            "administration": [
                {"schedule": schedule, "quantity": quantity, "rateQuantity": quantity}
            ],
            "maxVolumeToDeliver": quantity,
            "administrationInstruction": "Flush after each feed",
        },
        note=[{"text": "Review weekly"}],
    )


async def create_order(client, body: dict) -> int:
    """Create a nutrition order and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
