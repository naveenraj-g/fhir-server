"""Core PaymentNotice endpoint coverage.

PaymentNotice is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/paymentnotice.html#search).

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
from tests.integration.payment_notice.conftest import NOTICE_PERMS
from tests.integration.payment_notice.support import (
    BASE,
    claim_body,
    claim_response_body,
    create_claim,
    create_notice,
    create_organization,
    create_practitioner,
    create_response,
    full_body,
    notice_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=NOTICE_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    ids = {
        "claim": await create_claim(client, claim_body()),
        "response": await create_response(client, claim_response_body()),
        "organization": await create_organization(client),
        "practitioner": await create_practitioner(client),
    }
    body = full_body(ids)
    return await create_notice(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=notice_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "PaymentNotice"
    assert int(resp.json()["id"]) >= 730000


async def test_create_full_round_trip(client):
    notice, body = await _full(client)
    data = (await client.get(f"{BASE}/{notice}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ["active", "cancelled", "draft", "entered-in-error"])
async def test_every_status_round_trips(client, status):
    notice = await create_notice(client, notice_body(status=status))
    assert (await client.get(f"{BASE}/{notice}")).json()["status"] == status
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize(
    "element", ["status", "created", "payment", "recipient", "amount"]
)
async def test_required_elements(client, element):
    body = notice_body()
    del body[element]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"amount": "750"},
        {"request": "Claim/1"},
        {"identifier": "PAY-1"},
        {"paymentStatus": "paid"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=notice_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=notice_body(stauts="active"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"request": {"reference": "Claim/999999"}},
        {"response": {"reference": "ClaimResponse/999999"}},
        {"provider": {"reference": "Organization/999999"}},
        {"payee": {"reference": "Practitioner/999999"}},
        {"recipient": {"reference": "Organization/999999"}},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=notice_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_and_logical_references_are_stored_as_sent(client):
    extra = {
        "payment": {
            "reference": "https://other.example.org/fhir/PaymentReconciliation/1"
        },
        "request": {"reference": "https://other.example.org/fhir/Claim/1"},
        "response": {"identifier": {"system": "urn:r", "value": "R-1"}},
    }
    notice = await create_notice(client, notice_body(**extra))
    data = (await client.get(f"{BASE}/{notice}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    notice = await create_notice(client, notice_body())
    xml = await client.get(
        f"{BASE}/{notice}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    notice, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{notice}",
        json={
            "status": "cancelled",
            "paymentStatus": {"coding": [{"system": "urn:payment", "code": "cleared"}]},
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["paymentDate"] == "2026-01-15"  # untouched
    assert await _total(client, status="cancelled") == 1
    assert await _total(client, **{"payment-status": "cleared"}) == 1
    assert await _total(client, **{"payment-status": "paid"}) == 0


async def test_patch_null_clears(client):
    notice, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{notice}",
        json={
            "identifier": None,
            "request": None,
            "response": None,
            "provider": None,
            "paymentStatus": None,
        },
    )
    assert resp.status_code == 200, resp.text
    assert not {"identifier", "request", "provider"} & set(resp.json())
    for name in ("identifier", "request", "response", "provider", "payment-status"):
        found = await _total(client, _id=str(notice), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    notice = await create_notice(client, notice_body())
    resp = await client.patch(
        f"{BASE}/{notice}", json={"provider": {"reference": "Organization/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "provider" not in (await client.get(f"{BASE}/{notice}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "draft"})
    assert resp.status_code == 404


async def test_delete(client):
    notice, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{notice}")).status_code == 204
    assert (await client.get(f"{BASE}/{notice}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    notice = await create_notice(client, notice_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{notice}")).status_code == 404
    patched = await client.patch(f"{BASE}/{notice}", json={"status": "draft"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{notice}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["payment_notice:read"])
    resp = await client.post(BASE + "/", json=notice_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": NOTICE_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=notice_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/730000")).status_code == 403
