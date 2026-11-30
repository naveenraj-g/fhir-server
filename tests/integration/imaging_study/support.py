"""Shared helpers and payloads for ImagingStudy integration tests.

Request bodies are genuine FHIR R4 ImagingStudy JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.charge_item.support import charge_item_body, create_charge_item
from tests.integration.clinical_impression.support import (
    create_impression,
    impression_body,
)
from tests.integration.encounter.support import create_encounter, encounter_body
from tests.integration.observation.support import create_observation, observation_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_endpoint,
    create_organization,
    create_practitioner,
)
from tests.integration.service_request.support import (
    create_service_request,
    service_request_body,
)

__all__ = [
    "API",
    "BASE",
    "DCM",
    "ELSEWHERE",
    "SOP_SYSTEM",
    "STUDY_IDS",
    "charge_item_body",
    "concept",
    "create_charge_item",
    "create_encounter",
    "create_endpoint",
    "create_impression",
    "create_observation",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_service_request",
    "create_study",
    "encounter_body",
    "full_body",
    "impression_body",
    "observation_body",
    "series",
    "service_request_body",
    "study_body",
]

BASE = "/api/fhir/v1/imaging-studies"
API = "/api/fhir/v1"

STUDY_IDS = "https://fhir-server.dev/fhir/identifier-system/imaging-study"
DCM = "http://dicom.nema.org/resources/ontology/DCM"
SOP_SYSTEM = "urn:ietf:rfc:3986"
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


def series(uid: str = "1.2.3.1", modality: str = "CT", **extra) -> dict:
    return {"uid": uid, "modality": {"system": DCM, "code": modality}, **extra}


def study_body(**extra) -> dict:
    """A valid minimal ImagingStudy: R4 requires `status` and `subject`. The default subject is
    an absolute URL (not existence-checked)."""
    return {
        "resourceType": "ImagingStudy",
        "status": "available",
        "subject": {"reference": f"{ELSEWHERE}/Patient/1"},
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps patient / encounter / practitioner / organization / endpoint / order to public
    ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    practitioner = ref("practitioner", "Practitioner")
    endpoint = ref("endpoint", "Endpoint")
    return study_body(
        identifier=[
            {"system": STUDY_IDS, "value": "STUDY-1", "type": concept(V2_0203, "ACSN")}
        ],
        modality=[{"system": DCM, "code": "CT"}],
        subject=ref("patient", "Patient"),
        encounter=ref("encounter", "Encounter"),
        started="2026-01-15T09:30:00Z",
        basedOn=[ref("order", "ServiceRequest")],
        referrer=practitioner,
        interpreter=[practitioner],
        endpoint=[endpoint],
        numberOfSeries=1,
        numberOfInstances=1,
        procedureReference={"display": "Chest CT"},
        procedureCode=[concept("urn:procedure", "ct-chest")],
        location={"display": "Scanner room"},
        reasonCode=[concept("urn:reason", "pain", "Chest pain")],
        reasonReference=[{"display": "Chest pain"}],
        note=[{"text": "Contrast used"}],
        description="CT of the chest",
        series=[
            series(
                number=1,
                description="Axial",
                numberOfInstances=1,
                endpoint=[endpoint],
                bodySite={"system": "urn:site", "code": "chest", "display": "Chest"},
                laterality={"system": "urn:side", "code": "left"},
                specimen=[{"display": "None"}],
                started="2026-01-15T09:35:00Z",
                performer=[
                    {
                        "function": concept("urn:function", "performer"),
                        "actor": ref("organization", "Organization"),
                    }
                ],
                instance=[
                    {
                        "uid": "1.2.3.1.1",
                        "sopClass": {"system": SOP_SYSTEM, "code": "urn:oid:1.2.840.1"},
                        "number": 1,
                        "title": "Localizer",
                    }
                ],
            )
        ],
    )


async def create_study(client, body: dict) -> int:
    """Create an imaging study and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
