"""Shared helpers and payloads for substance integration tests.

Request bodies are genuine FHIR R4 Substance JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

BASE = "/api/fhir/v1/substances"
API = "/api/fhir/v1"

SUBSTANCE_IDS = "https://fhir-server.dev/fhir/identifier-system/substance"
CONTAINER_IDS = "https://fhir-server.dev/fhir/identifier-system/container"
CATEGORY = "http://terminology.hl7.org/CodeSystem/substance-category"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
SCT = "http://snomed.info/sct"
UCUM = "http://unitsofmeasure.org"


def substance_body(**extra) -> dict:
    """A valid minimal Substance: R4 requires `code`."""
    return {"resourceType": "Substance", "code": {"text": "Saline"}, **extra}


def ml(value: float) -> dict:
    return {"value": value, "unit": "mL", "system": UCUM, "code": "mL"}


def full_body(organization_id: int, component_id: int) -> dict:
    """Every R4 element, including the ones no search parameter reads (they must round-trip)."""
    return substance_body(
        identifier=[
            {
                "system": SUBSTANCE_IDS,
                "value": "SUB-1",
                "type": {"coding": [{"system": V2_0203, "code": "FILL"}]},
                "assigner": {"reference": f"Organization/{organization_id}"},
            }
        ],
        status="active",
        category=[{"coding": [{"system": CATEGORY, "code": "drug"}]}],
        code={"coding": [{"system": SCT, "code": "387390002", "display": "Saline"}]},
        description="Sodium chloride solution",
        instance=[
            {
                "identifier": {"system": CONTAINER_IDS, "value": "BOX-7"},
                "expiry": "2028-12-31",
                "quantity": ml(500),
            }
        ],
        ingredient=[
            {
                "quantity": {"numerator": ml(9), "denominator": ml(1000)},
                "substanceCodeableConcept": {"text": "Sodium chloride"},
            },
            {"substanceReference": {"reference": f"Substance/{component_id}"}},
        ],
    )


async def create_substance(client, body: dict) -> int:
    """Create a substance and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
