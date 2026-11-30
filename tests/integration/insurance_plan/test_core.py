"""Core InsurancePlan endpoint coverage.

InsurancePlan is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/insuranceplan.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.insurance_plan.conftest import PLAN_PERMS
from tests.integration.insurance_plan.support import (
    BASE,
    create_endpoint,
    create_location,
    create_organization,
    create_plan,
    full_body,
    plan_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=PLAN_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    ids = {
        "organization": await create_organization(client),
        "location": await create_location(client),
        "endpoint": await create_endpoint(client),
    }
    body = full_body(ids)
    return await create_plan(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=plan_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "InsurancePlan"
    assert int(resp.json()["id"]) >= 360000


async def test_create_full_round_trip(client):
    plan, body = await _full(client)
    data = (await client.get(f"{BASE}/{plan}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ["draft", "active", "retired", "unknown"])
async def test_every_status_round_trips(client, status):
    plan = await create_plan(client, plan_body(status=status))
    assert (await client.get(f"{BASE}/{plan}")).json()["status"] == status
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize(
    "extra",
    [
        {"coverage": [{"benefit": [{"type": {"text": "x"}}]}]},
        {"coverage": [{"type": {"text": "x"}}]},
        {"coverage": [{"type": {"text": "x"}, "benefit": [{}]}]},
        {"plan": [{"specificCost": [{"benefit": []}]}]},
        {"alias": "Gold"},
        {"ownedBy": "Organization/1"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=plan_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_unknown_status_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=plan_body(status="live"))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=plan_body(stauts="active"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"ownedBy": {"reference": "Organization/999999"}},
        {"administeredBy": {"reference": "Organization/999999"}},
        {"coverageArea": [{"reference": "Location/999999"}]},
        {"endpoint": [{"reference": "Endpoint/999999"}]},
        {"network": [{"reference": "Organization/999999"}]},
        {"plan": [{"network": [{"reference": "Organization/999999"}]}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=plan_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_and_logical_references_are_stored_as_sent(client):
    extra = {
        "ownedBy": {"reference": "https://other.example.org/fhir/Organization/1"},
        "administeredBy": {"identifier": {"system": "urn:o", "value": "O-1"}},
        "endpoint": [{"display": "Claims API"}],
    }
    plan = await create_plan(client, plan_body(**extra))
    data = (await client.get(f"{BASE}/{plan}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    plan = await create_plan(client, plan_body())
    xml = await client.get(f"{BASE}/{plan}", headers={"Accept": "application/fhir+xml"})
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    plan, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{plan}", json={"name": "Silver Plan", "status": "retired"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["alias"] == ["Gold", "GHP"]  # untouched
    assert await _total(client, name="silver") == 1
    assert await _total(client, name="gold") == 1  # still an alias
    assert await _total(client, name="gold health") == 0
    assert await _total(client, status="retired") == 1


async def test_patch_replaces_lists_and_null_clears(client):
    plan, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{plan}",
        json={
            "alias": [],
            "type": [],
            "contact": [],
            "endpoint": [],
            "identifier": None,
            "ownedBy": None,
            "administeredBy": None,
            "name": None,
            "status": None,
        },
    )
    assert resp.status_code == 200, resp.text
    assert not {"alias", "contact", "ownedBy", "name"} & set(resp.json())
    for name in (
        "name",
        "phonetic",
        "type",
        "address",
        "address-city",
        "address-use",
        "endpoint",
        "identifier",
        "owned-by",
        "administered-by",
        "status",
    ):
        found = await _total(client, _id=str(plan), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    plan = await create_plan(client, plan_body())
    resp = await client.patch(
        f"{BASE}/{plan}", json={"ownedBy": {"reference": "Organization/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "ownedBy" not in (await client.get(f"{BASE}/{plan}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "draft"})
    assert resp.status_code == 404


async def test_delete(client):
    plan, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{plan}")).status_code == 204
    assert (await client.get(f"{BASE}/{plan}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    plan = await create_plan(client, plan_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{plan}")).status_code == 404
    patched = await client.patch(f"{BASE}/{plan}", json={"status": "draft"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{plan}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["insurance_plan:read"])
    resp = await client.post(BASE + "/", json=plan_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": PLAN_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=plan_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/360000")).status_code == 403
