"""Core Account endpoint coverage.

Account is stored content-based: the request body (genuine FHIR R4 Account JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/account.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `status`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.account.conftest import ACCOUNT_PERMS
from tests.integration.account.support import (
    API,
    BASE,
    account_body,
    coverage_body,
    create_account,
    create_coverage,
    create_encounter,
    create_location,
    create_organization,
    create_patient,
    encounter_body,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=ACCOUNT_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    ids = {
        "patient": await create_patient(client),
        "organization": await create_organization(client),
        "location": await create_location(client),
        "coverage": await create_coverage(client, coverage_body()),
        "parent": await create_account(client, account_body(status="unknown")),
    }
    body = full_body(ids)
    return await create_account(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=account_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Account"
    assert int(resp.json()["id"]) >= 690000


async def test_create_full_round_trip(client):
    account, body = await _full(client)
    data = (await client.get(f"{BASE}/{account}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "status", ["active", "inactive", "entered-in-error", "on-hold", "unknown"]
)
async def test_every_status_round_trips(client, status):
    account = await create_account(client, account_body(status=status))
    assert (await client.get(f"{BASE}/{account}")).json()["status"] == status
    assert await _total(client, status=status) == 1


async def test_status_is_required(client):
    resp = await client.post(BASE + "/", json={"resourceType": "Account"})
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "closed"},
        {"coverage": [{"priority": 1}]},
        {"guarantor": [{"onHold": True}]},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=account_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=account_body(nmae="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": [{"reference": "Patient/999999"}]},
        {"owner": {"reference": "Organization/999999"}},
        {"coverage": [{"coverage": {"reference": "Coverage/999999"}}]},
        {"guarantor": [{"party": {"reference": "RelatedPerson/999999"}}]},
        {"partOf": {"reference": "Account/999999"}},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=account_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_unbuilt_references_are_stored_as_sent(client):
    extra = {
        "subject": [
            {"reference": "https://other.example.org/fhir/Patient/1"},
            {"identifier": {"system": "urn:s", "value": "S-1"}},
        ],
        "owner": {"reference": "CatalogEntry/999999"},
    }
    account = await create_account(client, account_body(**extra))
    data = (await client.get(f"{BASE}/{account}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_encounter_account_is_checked(client):
    account = await create_account(client, account_body())
    patient = await create_patient(client)
    subject = {"reference": f"Patient/{patient}"}
    ok = encounter_body(subject=subject, account=[{"reference": f"Account/{account}"}])
    await create_encounter(client, ok)
    missing = encounter_body(subject=subject, account=[{"reference": "Account/999999"}])
    resp = await client.post(f"{API}/encounters/", json=missing)
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    account = await create_account(client, account_body())
    xml = await client.get(
        f"{BASE}/{account}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    account, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{account}", json={"status": "on-hold"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == "Inpatient account"  # untouched
    assert await _total(client, status="on-hold") == 1
    assert await _total(client, status="active") == 0


async def test_patch_replaces_lists_and_null_clears(client):
    account, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{account}",
        json={"subject": [], "identifier": [], "owner": None, "servicePeriod": None},
    )
    assert resp.status_code == 200, resp.text
    assert not {"subject", "identifier", "owner", "servicePeriod"} & set(resp.json())
    for name in ("subject", "patient", "identifier", "owner", "period"):
        found = await _total(client, _id=str(account), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    account = await create_account(client, account_body())
    resp = await client.patch(
        f"{BASE}/{account}", json={"owner": {"reference": "Organization/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "owner" not in (await client.get(f"{BASE}/{account}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "active"})
    assert resp.status_code == 404


async def test_delete(client):
    account, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{account}")).status_code == 204
    assert (await client.get(f"{BASE}/{account}")).status_code == 404
    assert await _total(client) == 1  # the parent account stays


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    account = await create_account(client, account_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{account}")).status_code == 404
    patched = await client.patch(f"{BASE}/{account}", json={"status": "inactive"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{account}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["account:read"])
    resp = await client.post(BASE + "/", json=account_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": ACCOUNT_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=account_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/690000")).status_code == 403
