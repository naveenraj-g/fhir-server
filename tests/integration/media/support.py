"""Shared helpers and payloads for Media integration tests.

Request bodies are genuine FHIR R4 Media JSON (camelCase, nested datatypes), and every response
is FHIR R4 too."""

from tests.integration.clinical_impression.support import (
    create_impression,
    impression_body,
)
from tests.integration.encounter.support import create_encounter, encounter_body
from tests.integration.observation.support import create_observation, observation_body
from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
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
    "ELSEWHERE",
    "MEDIA_IDS",
    "concept",
    "create_encounter",
    "create_impression",
    "create_media",
    "create_observation",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_service_request",
    "encounter_body",
    "full_body",
    "impression_body",
    "media_body",
    "observation_body",
    "service_request_body",
]

BASE = "/api/fhir/v1/media"
API = "/api/fhir/v1"

MEDIA_IDS = "https://fhir-server.dev/fhir/identifier-system/media"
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


def media_body(**extra) -> dict:
    """A valid minimal Media: R4 requires `status` and `content`."""
    return {
        "resourceType": "Media",
        "status": "completed",
        "content": {"title": "Recording"},
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element (one choice of each [x]), including the ones no search parameter reads;
    they must round-trip. `ids` maps patient / encounter / practitioner / organization / order
    to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return media_body(
        identifier=[
            {"system": MEDIA_IDS, "value": "MEDIA-1", "type": concept(V2_0203, "ACSN")}
        ],
        basedOn=[ref("order", "ServiceRequest")],
        partOf=[ref("order", "ServiceRequest")],
        type=concept("urn:type", "image", "Image"),
        modality=concept("urn:modality", "camera"),
        view=concept("urn:view", "anterior"),
        subject=ref("patient", "Patient"),
        encounter=ref("encounter", "Encounter"),
        createdDateTime="2026-01-15T09:30:00Z",
        issued="2026-01-15T10:00:00Z",
        operator=ref("practitioner", "Practitioner"),
        reasonCode=[concept("urn:reason", "wound")],
        bodySite=concept("urn:site", "forearm", "Forearm"),
        deviceName="Ward camera",
        device={"display": "Camera 3"},
        height=480,
        width=640,
        frames=1,
        duration=1.5,
        content={
            "contentType": "image/jpeg",
            "data": "aGVsbG8=",
            "url": "https://fhir-server.dev/fhir/media/forearm.jpg",
            "title": "Forearm photo",
        },
        note=[{"text": "Taken at review"}],
    )


async def create_media(client, body: dict) -> int:
    """Create a media record and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
