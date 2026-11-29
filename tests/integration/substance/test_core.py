"""Core substance endpoint coverage.

Substance is stored content-based: the request body (genuine FHIR R4 Substance JSON) is validated
and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters
are indexed (https://www.hl7.org/fhir/R4/substance.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `code`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.practitioner_role.support import create_organization
from tests.integration.substance.conftest import SUBSTANCE_PERMS
from tests.integration.substance.support import (
    BASE,
    create_substance,
    full_body,
    substance_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=SUBSTANCE_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    organization = await create_organization(client)
    component = await create_substance(client, substance_body(code={"text": "Water"}))
    body = full_body(organization, component)
    return await create_substance(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=substance_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Substance"
    assert int(resp.json()["id"]) >= 640000


async def test_create_full_round_trip(client):
    substance, body = await _full(client)
    data = (await client.get(f"{BASE}/{substance}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ["active", "inactive", "entered-in-error"])
async def test_every_status_round_trips(client, status):
    substance = await create_substance(client, substance_body(status=status))
    assert (await client.get(f"{BASE}/{substance}")).json()["status"] == status


async def test_create_ignores_server_managed_id_and_meta(client):
    body = substance_body(id="999", meta={"lastUpdated": "2000-01-01T00:00:00Z"})
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    assert resp.json()["id"] != "999"
    assert not resp.json()["meta"]["lastUpdated"].startswith("2000")


async def test_code_is_required(client):
    resp = await client.post(BASE + "/", json={"resourceType": "Substance"})
    assert resp.status_code == 422, resp.text


async def test_bad_status_and_non_fhir_key_are_rejected(client, native_validation):
    for body in (substance_body(status="gone"), substance_body(lot_number="1")):
        resp = await client.post(BASE + "/", json=body)
        assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"ingredient": [{"substanceReference": {"reference": "Substance/999999"}}]},
        {"identifier": [{"value": "x", "assigner": {"reference": "Organization/9"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=substance_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_and_logical_references_are_stored_as_sent(client):
    ingredient = [
        {"substanceReference": {"reference": "https://other.example.org/Substance/1"}},
        {"substanceReference": {"identifier": {"system": "urn:s", "value": "S-1"}}},
    ]
    substance = await create_substance(client, substance_body(ingredient=ingredient))
    data = (await client.get(f"{BASE}/{substance}")).json()
    assert data["ingredient"] == ingredient


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    substance = await create_substance(client, substance_body())
    xml = await client.get(
        f"{BASE}/{substance}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    substance, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{substance}", json={"status": "inactive"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["description"] == "Sodium chloride solution"  # untouched
    assert await _total(client, status="inactive") == 1
    assert await _total(client, status="active") == 0


async def test_patch_replaces_lists_and_empty_clears(client):
    substance, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{substance}",
        json={"instance": [], "ingredient": [], "category": None},
    )
    assert resp.status_code == 200, resp.text
    assert not {"instance", "ingredient", "category"} & set(resp.json())
    for params in (
        {"quantity": "500"},
        {"expiry": "2028"},
        {"container-identifier": "BOX-7"},
        {"category": "drug"},
        {"code:text": "Sodium"},
    ):
        assert await _total(client, **params) == 0


async def test_patch_with_dangling_reference_writes_nothing(client):
    substance = await create_substance(client, substance_body())
    resp = await client.patch(
        f"{BASE}/{substance}",
        json={"ingredient": [{"substanceReference": {"reference": "Substance/9"}}]},
    )
    assert resp.status_code == 422, resp.text
    assert "ingredient" not in (await client.get(f"{BASE}/{substance}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "active"})
    assert resp.status_code == 404


async def test_delete(client):
    substance = await create_substance(client, substance_body())
    assert (await client.delete(f"{BASE}/{substance}")).status_code == 204
    assert (await client.get(f"{BASE}/{substance}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    substance = await create_substance(client, substance_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{substance}")).status_code == 404
    patched = await client.patch(f"{BASE}/{substance}", json={"status": "inactive"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{substance}")).status_code == 404
    assert await _total(client) == 0
    # another organization's substance cannot be an ingredient either
    body = substance_body(
        ingredient=[{"substanceReference": {"reference": f"Substance/{substance}"}}]
    )
    assert (await client.post(BASE + "/", json=body)).status_code == 422


async def test_missing_scope_is_403(client):
    _as_user(permissions=["substance:read"])
    resp = await client.post(BASE + "/", json=substance_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": SUBSTANCE_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=substance_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/640000")).status_code == 403
