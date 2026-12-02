"""Shared helpers and payloads for Library integration tests.

Request bodies are genuine FHIR R4 Library JSON (camelCase, nested datatypes), and every response
is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import create_organization

__all__ = [
    "API",
    "BASE",
    "LIBRARY_IDS",
    "LIBRARY_TYPE",
    "URL",
    "concept",
    "create_library",
    "create_organization",
    "create_patient",
    "full_body",
    "library_body",
    "logic_library",
]

BASE = "/api/fhir/v1/libraries"
API = "/api/fhir/v1"

LIBRARY_IDS = "https://fhir-server.dev/fhir/identifier-system/library"
LIBRARY_TYPE = "http://terminology.hl7.org/CodeSystem/library-type"
URL = "https://fhir-server.dev/fhir/Library"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"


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


def logic_library() -> dict:
    return concept(LIBRARY_TYPE, "logic-library", "Logic Library")


def library_body(**extra) -> dict:
    """A valid minimal Library: R4 requires `status` and `type`."""
    return {
        "resourceType": "Library",
        "status": "active",
        "type": logic_library(),
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads (they must round-trip).
    `ids` maps organization / group to public ids."""
    organization = {"reference": f"Organization/{ids['organization']}"}
    return library_body(
        url=f"{URL}/helpers",
        identifier=[
            {
                "system": LIBRARY_IDS,
                "value": "LIB-1",
                "type": concept(V2_0203, "FILL"),
                "assigner": organization,
            }
        ],
        version="1.0.0",
        name="FHIRHelpers",
        title="FHIR Helpers",
        subtitle="Conversions between FHIR and CQL",
        experimental=False,
        subjectReference={"reference": f"Group/{ids['group']}"},
        date="2026-01-15",
        publisher="Example publisher",
        contact=[{"name": "Library desk"}],
        description="Helper functions",
        useContext=[
            {
                "code": {"system": "urn:uc", "code": "focus"},
                "valueReference": organization,
            }
        ],
        jurisdiction=[concept("urn:iso:std:iso:3166", "IN")],
        purpose="Convert",
        usage="Include it",
        copyright="(c)",
        approvalDate="2025-12-01",
        lastReviewDate="2025-12-15",
        effectivePeriod={"start": "2026-01-01", "end": "2026-12-31"},
        topic=[concept("urn:topic", "assessment")],
        author=[{"name": "Author"}],
        editor=[{"name": "Editor"}],
        reviewer=[{"name": "Reviewer"}],
        endorser=[{"name": "Endorser"}],
        relatedArtifact=[
            {"type": "depends-on", "resource": f"{URL}/model-info|1.0.0"},
            {"type": "predecessor", "resource": f"{URL}/helpers-old"},
        ],
        parameter=[{"name": "Patient", "use": "out", "type": "Patient"}],
        dataRequirement=[{"type": "Patient"}],
        content=[
            {"contentType": "text/cql", "data": "bGlicmFyeSBGSElSSGVscGVycw=="},
            {"contentType": "application/elm+json", "url": f"{URL}/helpers.json"},
        ],
    )


async def create_library(client, body: dict) -> int:
    """Create a library and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_group(client) -> int:
    resp = await client.post(f"{API}/groups/", json={"type": "person", "actual": False})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


__all__.append("create_group")
