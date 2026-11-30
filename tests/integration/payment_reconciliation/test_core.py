"""Core PaymentReconciliation endpoint coverage.

PaymentReconciliation is stored content-based: the request body (genuine FHIR R4 JSON) is
validated and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search
parameters are indexed (https://www.hl7.org/fhir/R4/paymentreconciliation.html#search).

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
from tests.integration.payment_reconciliation.conftest import RECON_PERMS
from tests.integration.payment_reconciliation.support import (
    API,
    BASE,
    create_organization,
    create_practitioner,
    create_reconciliation,
    create_task,
    full_body,
    reconciliation_body,
    task_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=RECON_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    ids = {
        "task": await create_task(client, task_body()),
        "organization": await create_organization(client),
        "practitioner": await create_practitioner(client),
    }
    body = full_body(ids)
    return await create_reconciliation(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=reconciliation_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "PaymentReconciliation"
    assert int(resp.json()["id"]) >= 740000


async def test_create_full_round_trip(client):
    record, body = await _full(client)
    data = (await client.get(f"{BASE}/{record}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ["active", "cancelled", "draft", "entered-in-error"])
async def test_every_status_round_trips(client, status):
    record = await create_reconciliation(client, reconciliation_body(status=status))
    assert (await client.get(f"{BASE}/{record}")).json()["status"] == status
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize("outcome", ["queued", "complete", "error", "partial"])
async def test_every_outcome_round_trips(client, outcome):
    await create_reconciliation(client, reconciliation_body(outcome=outcome))
    assert await _total(client, outcome=outcome) == 1


@pytest.mark.parametrize(
    "element", ["status", "created", "paymentDate", "paymentAmount"]
)
async def test_required_elements(client, element):
    body = reconciliation_body()
    del body[element]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"detail": [{"amount": {"value": 1}}]},
        {"paymentAmount": "750"},
        {"request": "Task/1"},
        {"identifier": "RECON-1"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=reconciliation_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=reconciliation_body(stauts="active"))
    assert resp.status_code == 422, resp.text


async def test_unknown_outcome_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=reconciliation_body(outcome="done"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"paymentIssuer": {"reference": "Organization/999999"}},
        {"request": {"reference": "Task/999999"}},
        {"requestor": {"reference": "Practitioner/999999"}},
        {
            "detail": [
                {
                    "type": {"text": "x"},
                    "response": {"reference": "ClaimResponse/999999"},
                }
            ]
        },
        {
            "detail": [
                {"type": {"text": "x"}, "payee": {"reference": "Organization/999999"}}
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=reconciliation_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_and_logical_references_are_stored_as_sent(client):
    extra = {
        "paymentIssuer": {"identifier": {"system": "urn:o", "value": "O-1"}},
        "request": {"reference": "https://other.example.org/fhir/Task/1"},
        "requestor": {"display": "Example hospital"},
    }
    record = await create_reconciliation(client, reconciliation_body(**extra))
    data = (await client.get(f"{BASE}/{record}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_payment_notice_payment_is_checked_against_it(client):
    record = await create_reconciliation(client, reconciliation_body())
    notice = {
        "status": "active",
        "created": "2026-02-03",
        "recipient": {"display": "Example recipient"},
        "amount": {"value": 750, "currency": "INR"},
    }
    ok = await client.post(
        f"{API}/payment-notices/",
        json={**notice, "payment": {"reference": f"PaymentReconciliation/{record}"}},
    )
    assert ok.status_code == 201, ok.text
    missing = await client.post(
        f"{API}/payment-notices/",
        json={**notice, "payment": {"reference": "PaymentReconciliation/999999"}},
    )
    assert missing.status_code == 422, missing.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    record = await create_reconciliation(client, reconciliation_body())
    xml = await client.get(
        f"{BASE}/{record}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"status": "cancelled", "disposition": "Reversed", "outcome": "error"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["paymentDate"] == "2026-02-02"  # untouched
    assert await _total(client, status="cancelled") == 1
    assert await _total(client, disposition="reversed") == 1
    assert await _total(client, disposition="payment") == 0
    assert await _total(client, outcome="error") == 1


async def test_patch_null_clears(client):
    record, _ = await _full(client)
    names = {
        "identifier": "identifier",
        "paymentIssuer": "payment-issuer",
        "request": "request",
        "requestor": "requestor",
        "outcome": "outcome",
        "disposition": "disposition",
    }
    resp = await client.patch(f"{BASE}/{record}", json=dict.fromkeys(names))
    assert resp.status_code == 200, resp.text
    assert not set(names) & set(resp.json())
    for name in names.values():
        found = await _total(client, _id=str(record), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    record = await create_reconciliation(client, reconciliation_body())
    resp = await client.patch(
        f"{BASE}/{record}", json={"request": {"reference": "Task/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "request" not in (await client.get(f"{BASE}/{record}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "draft"})
    assert resp.status_code == 404


async def test_delete(client):
    record, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{record}")).status_code == 204
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    record = await create_reconciliation(client, reconciliation_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    patched = await client.patch(f"{BASE}/{record}", json={"status": "draft"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["payment_reconciliation:read"])
    resp = await client.post(BASE + "/", json=reconciliation_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": RECON_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    created = await client.post(BASE + "/", json=reconciliation_body())
    assert created.status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/740000")).status_code == 403
