"""Core DocumentManifest endpoint coverage.

DocumentManifest is stored content-based: the request body (genuine FHIR R4 JSON) is validated
and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters
are indexed (https://www.hl7.org/fhir/R4/documentmanifest.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `status` and at least one `content`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.document_manifest.conftest import MANIFEST_PERMS
from tests.integration.document_manifest.support import (
    API,
    BASE,
    create_manifest,
    create_patient,
    create_targets,
    full_body,
    manifest_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that is not FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=MANIFEST_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    body = full_body(await create_targets(client))
    return await create_manifest(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=manifest_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "DocumentManifest"
    assert int(resp.json()["id"]) >= 930000


async def test_create_full_round_trip(client):
    manifest, body = await _full(client)
    data = (await client.get(f"{BASE}/{manifest}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ("current", "superseded", "entered-in-error"))
async def test_every_status_round_trips(client, status):
    await create_manifest(client, manifest_body(status=status))
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "retired"},
        {"author": {"reference": "Practitioner/1"}},
        {"content": {"reference": "Patient/1"}},
        {"related": [{"identifier": "x"}]},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=manifest_body(**extra))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize("missing", ("status", "content"))
async def test_required_elements(client, missing):
    body = manifest_body()
    del body[missing]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=manifest_body(topic="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": {"reference": "Patient/999999"}},
        {"author": [{"reference": "Practitioner/999999"}]},
        {"author": [{"reference": "Organization/999999"}]},
        {"recipient": [{"reference": "Patient/999999"}]},
        {"content": [{"reference": "Patient/999999"}]},
        {"related": [{"ref": {"reference": "Practitioner/999999"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=manifest_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_logical_and_external_references_are_stored_as_sent(client):
    extra = {
        "subject": {"identifier": {"system": "urn:s", "value": "S-1"}},
        "author": [{"reference": "https://other.fhir-server.dev/fhir/Practitioner/1"}],
        "content": [{"reference": "https://other.fhir-server.dev/fhir/Patient/1"}],
    }
    manifest = await create_manifest(client, manifest_body(**extra))
    data = (await client.get(f"{BASE}/{manifest}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_a_manifest_is_checked(client):
    manifest = await create_manifest(client, manifest_body())
    patient = await create_patient(client)

    def condition(target: str) -> dict:
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": target}]}],
        }

    ok = await client.post(
        f"{API}/conditions/", json=condition(f"DocumentManifest/{manifest}")
    )
    assert ok.status_code == 201, ok.text
    resp = await client.post(
        f"{API}/conditions/", json=condition("DocumentManifest/999999")
    )
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    manifest = await create_manifest(client, manifest_body())
    xml = await client.get(
        f"{BASE}/{manifest}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    manifest, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{manifest}",
        json={
            "status": "superseded",
            "description": "Replaced pack",
            "recipient": None,
            "content": [{"identifier": {"system": "urn:i", "value": "NEW"}}],
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["source"] == "https://fhir-server.dev/source/a"  # untouched
    assert await _total(client, status="superseded") == 1
    assert await _total(client, status="current") == 0
    assert await _total(client, description="replaced") == 1
    assert await _total(client, description="discharge") == 0
    assert await _total(client, _id=str(manifest), **{"recipient:missing": "true"}) == 1


async def test_patch_null_clears(client):
    manifest, _ = await _full(client)
    cleared = {
        "type": "type",
        "subject": "subject",
        "created": "created",
        "author": "author",
        "recipient": "recipient",
        "source": "source",
        "description": "description",
        "related": "related-ref",
    }
    resp = await client.patch(
        f"{BASE}/{manifest}", json={element: None for element in cleared}
    )
    assert resp.status_code == 200, resp.text
    assert not set(cleared) & set(resp.json())
    for name in cleared.values():
        found = await _total(client, _id=str(manifest), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    manifest = await create_manifest(client, manifest_body())
    resp = await client.patch(
        f"{BASE}/{manifest}", json={"subject": {"reference": "Patient/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "subject" not in (await client.get(f"{BASE}/{manifest}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"description": "x"})
    assert resp.status_code == 404


async def test_delete(client):
    manifest, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{manifest}")).status_code == 204
    assert (await client.get(f"{BASE}/{manifest}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    manifest = await create_manifest(client, manifest_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{manifest}")).status_code == 404
    patched = await client.patch(f"{BASE}/{manifest}", json={"description": "x"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{manifest}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["document_manifest:read"])
    resp = await client.post(BASE + "/", json=manifest_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": MANIFEST_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=manifest_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/930000")).status_code == 403
