"""Shared helpers and payloads for DocumentManifest integration tests.

Request bodies are genuine FHIR R4 DocumentManifest JSON (camelCase, nested datatypes), and
every response is FHIR R4 too."""

from tests.integration.patient.support import create_patient
from tests.integration.practitioner_role.support import (
    create_organization,
    create_practitioner,
)

__all__ = [
    "API",
    "BASE",
    "IDS",
    "create_device",
    "create_manifest",
    "create_organization",
    "create_patient",
    "create_practitioner",
    "create_targets",
    "full_body",
    "manifest_body",
]

BASE = "/api/fhir/v1/document-manifests"
API = "/api/fhir/v1"

IDS = "https://fhir-server.dev/fhir/identifier-system/document-manifest"
ACT_CODE = "http://terminology.hl7.org/CodeSystem/v3-ActCode"


def manifest_body(**extra) -> dict:
    """A valid minimal DocumentManifest: R4 requires `status` and at least one `content`. The
    item is named by a logical identifier, so no other record has to exist."""
    return {
        "resourceType": "DocumentManifest",
        "status": "current",
        "content": [{"identifier": {"system": IDS + "-item", "value": "ITEM-1"}}],
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps practitioner / organization / device / patient to public ids."""

    def ref(kind: str, resource: str) -> dict:
        return {"reference": f"{resource}/{ids[kind]}"}

    return manifest_body(
        masterIdentifier={"system": IDS, "value": "MASTER-1"},
        identifier=[{"system": IDS, "value": "DM-1"}],
        type={"coding": [{"system": ACT_CODE, "code": "LABS", "display": "Labs"}]},
        subject=ref("patient", "Patient"),
        created="2026-01-15T10:00:00Z",
        author=[
            ref("practitioner", "Practitioner"),
            ref("organization", "Organization"),
        ],
        recipient=[ref("organization", "Organization"), ref("patient", "Patient")],
        source="https://fhir-server.dev/source/a",
        description="Discharge documents",
        content=[ref("patient", "Patient"), ref("practitioner", "Practitioner")],
        related=[
            {
                "identifier": {"system": IDS, "value": "DM-0"},
                "ref": ref("practitioner", "Practitioner"),
            }
        ],
    )


async def create_manifest(client, body: dict) -> int:
    """Create a document manifest and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_device(client) -> int:
    resp = await client.post(f"{API}/devices/", json={"status": "active"})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_targets(client) -> dict:
    """One real record of everything a DocumentManifest can point at."""
    return {
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "device": await create_device(client),
        "patient": await create_patient(client),
    }
