"""Core Invoice endpoint coverage.

Invoice is stored content-based: the request body (genuine FHIR R4 Invoice JSON) is validated
and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters
are indexed (https://www.hl7.org/fhir/R4/invoice.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires only `status`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.invoice.conftest import INVOICE_PERMS
from tests.integration.invoice.support import (
    BASE,
    account_body,
    charge_item_body,
    create_account,
    create_charge_item,
    create_invoice,
    create_organization,
    create_patient,
    create_practitioner,
    full_body,
    invoice_body,
    money,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=INVOICE_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    ids = {
        "patient": await create_patient(client),
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "account": await create_account(client, account_body()),
        "charge_item": await create_charge_item(client, charge_item_body()),
    }
    body = full_body(ids)
    return await create_invoice(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=invoice_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Invoice"
    assert int(resp.json()["id"]) >= 210000


async def test_create_full_round_trip(client):
    invoice, body = await _full(client)
    data = (await client.get(f"{BASE}/{invoice}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "status", ["draft", "issued", "balanced", "cancelled", "entered-in-error"]
)
async def test_every_status_round_trips(client, status):
    invoice = await create_invoice(client, invoice_body(status=status))
    assert (await client.get(f"{BASE}/{invoice}")).json()["status"] == status
    assert await _total(client, status=status) == 1


async def test_status_is_required(client):
    resp = await client.post(BASE + "/", json={"resourceType": "Invoice"})
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "paid"},
        {"participant": [{"role": {"text": "x"}}]},
        {"lineItem": [{"priceComponent": [{"amount": money(1)}]}]},
        {"totalNet": {"value": "ten"}},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=invoice_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=invoice_body(stauts="balanced"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": {"reference": "Patient/999999"}},
        {"recipient": {"reference": "RelatedPerson/999999"}},
        {"issuer": {"reference": "Organization/999999"}},
        {"account": {"reference": "Account/999999"}},
        {"participant": [{"actor": {"reference": "Practitioner/999999"}}]},
        {"lineItem": [{"chargeItemReference": {"reference": "ChargeItem/999999"}}]},
        {"note": [{"authorReference": {"reference": "Patient/999999"}, "text": "x"}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=invoice_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_and_logical_references_are_stored_as_sent(client):
    extra = {
        "subject": {"reference": "https://other.example.org/fhir/Patient/1"},
        "issuer": {"identifier": {"system": "urn:o", "value": "O-1"}},
        "account": {"display": "Ward account"},
    }
    invoice = await create_invoice(client, invoice_body(**extra))
    data = (await client.get(f"{BASE}/{invoice}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    invoice = await create_invoice(client, invoice_body())
    xml = await client.get(
        f"{BASE}/{invoice}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    invoice, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{invoice}", json={"totalNet": money(500), "status": "balanced"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["paymentTerms"] == "Due on receipt"  # untouched
    assert await _total(client, totalnet="500") == 1
    assert await _total(client, totalnet="750") == 0
    assert await _total(client, status="balanced") == 1


async def test_patch_replaces_lists_and_null_clears(client):
    invoice, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{invoice}",
        json={
            "participant": [],
            "account": None,
            "issuer": None,
            "date": None,
            "totalNet": None,
            "totalGross": None,
        },
    )
    assert resp.status_code == 200, resp.text
    assert not {"participant", "account", "issuer", "totalNet"} & set(resp.json())
    for name in (
        "participant",
        "participant-role",
        "account",
        "issuer",
        "date",
        "totalnet",
        "totalgross",
    ):
        found = await _total(client, _id=str(invoice), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_rejected_patch_writes_nothing(client):
    invoice = await create_invoice(client, invoice_body())
    resp = await client.patch(
        f"{BASE}/{invoice}", json={"account": {"reference": "Account/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "account" not in (await client.get(f"{BASE}/{invoice}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "balanced"})
    assert resp.status_code == 404


async def test_delete(client):
    invoice, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{invoice}")).status_code == 204
    assert (await client.get(f"{BASE}/{invoice}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    invoice = await create_invoice(client, invoice_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{invoice}")).status_code == 404
    patched = await client.patch(f"{BASE}/{invoice}", json={"status": "balanced"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{invoice}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["invoice:read"])
    resp = await client.post(BASE + "/", json=invoice_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": INVOICE_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=invoice_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/210000")).status_code == 403
