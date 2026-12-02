"""Core List endpoint coverage.

List is stored content-based: the request body (genuine FHIR R4 List JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/list.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `status` and `mode`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.list_resource.conftest import LIST_PERMS
from tests.integration.list_resource.support import (
    BASE,
    create_encounter,
    create_list,
    create_organization,
    create_patient,
    create_practitioner,
    encounter_body,
    full_body,
    list_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=LIST_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    patient = await create_patient(client)
    encounter = await create_encounter(
        client, encounter_body(subject={"reference": f"Patient/{patient}"})
    )
    practitioner = await create_practitioner(client)
    organization = await create_organization(client)
    body = full_body(patient, encounter, practitioner, organization)
    return await create_list(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=list_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "List"
    assert int(resp.json()["id"]) >= 660000


async def test_create_full_round_trip(client):
    list_id, body = await _full(client)
    data = (await client.get(f"{BASE}/{list_id}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ["current", "retired", "entered-in-error"])
async def test_every_status_round_trips(client, status):
    list_id = await create_list(client, list_body(status=status))
    assert (await client.get(f"{BASE}/{list_id}")).json()["status"] == status


@pytest.mark.parametrize("mode", ["working", "snapshot", "changes"])
async def test_every_mode_round_trips(client, mode):
    list_id = await create_list(client, list_body(mode=mode))
    assert (await client.get(f"{BASE}/{list_id}")).json()["mode"] == mode


@pytest.mark.parametrize("missing", ["status", "mode"])
async def test_required_elements(client, missing):
    body = list_body()
    del body[missing]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize("extra", [{"status": "done"}, {"mode": "draft"}])
async def test_bad_codes_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=list_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_entry_without_item_is_rejected(client):
    resp = await client.post(BASE + "/", json=list_body(entry=[{"deleted": True}]))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=list_body(titel="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": {"reference": "Patient/999999"}},
        {"encounter": {"reference": "Encounter/999999"}},
        {"source": {"reference": "Practitioner/999999"}},
        {"entry": [{"item": {"reference": "Observation/999999"}}]},
        {"entry": [{"item": {"reference": "List/999999"}}]},
        {"note": [{"text": "a", "authorReference": {"reference": "Patient/9"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=list_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_unbuilt_references_are_stored_as_sent(client):
    entry = [
        {"item": {"reference": "https://other.example.org/fhir/Observation/1"}},
        {"item": {"identifier": {"system": "urn:e", "value": "E-1"}}},
        {"item": {"reference": "CatalogEntry/999999"}},
    ]
    list_id = await create_list(client, list_body(entry=entry))
    assert (await client.get(f"{BASE}/{list_id}")).json()["entry"] == entry


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    list_id = await create_list(client, list_body())
    xml = await client.get(
        f"{BASE}/{list_id}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    list_id, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{list_id}", json={"status": "retired"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "Current problems"  # untouched
    assert await _total(client, status="retired") == 1
    assert await _total(client, status="current") == 0


async def test_patch_replaces_lists_and_null_clears(client):
    list_id, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{list_id}",
        json={"entry": [], "note": [], "identifier": [], "subject": None},
    )
    assert resp.status_code == 200, resp.text
    assert not {"entry", "note", "identifier", "subject"} & set(resp.json())
    for name in ("item", "notes", "identifier", "subject", "patient"):
        assert await _total(client, **{f"{name}:missing": "true"}) == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    list_id = await create_list(client, list_body())
    resp = await client.patch(
        f"{BASE}/{list_id}", json={"subject": {"reference": "Patient/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "subject" not in (await client.get(f"{BASE}/{list_id}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "current"})
    assert resp.status_code == 404


async def test_delete(client):
    list_id, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{list_id}")).status_code == 204
    assert (await client.get(f"{BASE}/{list_id}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    list_id = await create_list(client, list_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{list_id}")).status_code == 404
    patched = await client.patch(f"{BASE}/{list_id}", json={"status": "retired"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{list_id}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["list:read"])
    resp = await client.post(BASE + "/", json=list_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": LIST_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=list_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/660000")).status_code == 403
