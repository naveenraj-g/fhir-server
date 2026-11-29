"""Core ChargeItemDefinition endpoint coverage.

The resource is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/chargeitemdefinition.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `url` and `status`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.charge_item_definition.conftest import DEFINITION_PERMS
from tests.integration.charge_item_definition.support import (
    BASE,
    create_definition,
    create_medication,
    create_organization,
    definition_body,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=DEFINITION_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    body = full_body(
        {
            "organization": await create_organization(client),
            "medication": await create_medication(client),
        }
    )
    return await create_definition(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=definition_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "ChargeItemDefinition"
    assert int(resp.json()["id"]) >= 710000


async def test_create_full_round_trip(client):
    definition, body = await _full(client)
    data = (await client.get(f"{BASE}/{definition}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ["draft", "active", "retired", "unknown"])
async def test_every_status_round_trips(client, status):
    definition = await create_definition(client, definition_body(status=status))
    assert (await client.get(f"{BASE}/{definition}")).json()["status"] == status
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize("missing", ["url", "status"])
async def test_required_elements(client, missing):
    body = definition_body()
    del body[missing]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


async def test_bad_status_is_rejected(client):
    resp = await client.post(BASE + "/", json=definition_body(status="live"))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=definition_body(titel="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"instance": [{"reference": "Medication/999999"}]},
        {"identifier": [{"assigner": {"reference": "Organization/999999"}}]},
        {
            "useContext": [
                {"code": {}, "valueReference": {"reference": "Organization/999999"}}
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=definition_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_canonicals_and_external_references_are_stored_as_sent(client):
    extra = {
        "partOf": [
            "ChargeItemDefinition/999999"
        ],  # a canonical string, not a Reference
        "instance": [
            {"reference": "https://other.example.org/fhir/Device/1"},
            {"identifier": {"system": "urn:i", "value": "I-1"}},
        ],
    }
    definition = await create_definition(client, definition_body(**extra))
    data = (await client.get(f"{BASE}/{definition}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    definition = await create_definition(client, definition_body())
    xml = await client.get(
        f"{BASE}/{definition}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    definition, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{definition}", json={"status": "retired"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "Consultation tariff"  # untouched
    assert await _total(client, status="retired") == 1
    assert await _total(client, status="active") == 0


async def test_patch_replaces_lists_and_null_clears(client):
    definition, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{definition}",
        json={
            "useContext": [],
            "jurisdiction": [],
            "identifier": [],
            "title": None,
            "effectivePeriod": None,
        },
    )
    assert resp.status_code == 200, resp.text
    assert not {"useContext", "identifier", "title"} & set(resp.json())
    for name in (
        "context",
        "context-type",
        "jurisdiction",
        "identifier",
        "title",
        "effective",
    ):
        assert await _total(client, **{f"{name}:missing": "true"}) == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    definition = await create_definition(client, definition_body())
    resp = await client.patch(
        f"{BASE}/{definition}",
        json={"instance": [{"reference": "Medication/999999"}]},
    )
    assert resp.status_code == 422, resp.text
    assert "instance" not in (await client.get(f"{BASE}/{definition}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "active"})
    assert resp.status_code == 404


async def test_delete(client):
    definition, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{definition}")).status_code == 204
    assert (await client.get(f"{BASE}/{definition}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    definition = await create_definition(client, definition_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{definition}")).status_code == 404
    patched = await client.patch(f"{BASE}/{definition}", json={"status": "draft"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{definition}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["charge_item_definition:read"])
    resp = await client.post(BASE + "/", json=definition_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": DEFINITION_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=definition_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/710000")).status_code == 403
