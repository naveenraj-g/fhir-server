"""Core ChargeItem endpoint coverage.

ChargeItem is stored content-based: the request body (genuine FHIR R4 ChargeItem JSON) is
validated and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search
parameters are indexed (https://www.hl7.org/fhir/R4/chargeitem.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `status`, `code` and `subject`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.charge_item.conftest import CHARGE_PERMS
from tests.integration.charge_item.support import (
    BASE,
    account_body,
    charge_item_body,
    create_account,
    create_charge_item,
    create_encounter,
    create_observation,
    create_organization,
    create_patient,
    create_practitioner,
    encounter_body,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=CHARGE_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    patient = await create_patient(client)
    ids = {
        "patient": patient,
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "encounter": await create_encounter(
            client, encounter_body(subject={"reference": f"Patient/{patient}"})
        ),
        "account": await create_account(client, account_body()),
        "observation": await create_observation(client),
        "parent": await create_charge_item(client, charge_item_body(status="planned")),
    }
    body = full_body(ids)
    return await create_charge_item(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=charge_item_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "ChargeItem"
    assert int(resp.json()["id"]) >= 700000


async def test_create_full_round_trip(client):
    item, body = await _full(client)
    data = (await client.get(f"{BASE}/{item}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "status",
    [
        "planned",
        "billable",
        "not-billable",
        "aborted",
        "billed",
        "entered-in-error",
        "unknown",
    ],
)
async def test_every_status_round_trips(client, status):
    item = await create_charge_item(client, charge_item_body(status=status))
    assert (await client.get(f"{BASE}/{item}")).json()["status"] == status


@pytest.mark.parametrize("missing", ["status", "code", "subject"])
async def test_required_elements(client, missing):
    body = charge_item_body()
    del body[missing]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "done"},
        {"performer": [{"function": {"text": "x"}}]},
        {"factorOverride": "high"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=charge_item_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=charge_item_body(stauts="billed"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": {"reference": "Patient/999999"}},
        {"context": {"reference": "Encounter/999999"}},
        {"enterer": {"reference": "Practitioner/999999"}},
        {"performer": [{"actor": {"reference": "Organization/999999"}}]},
        {"performingOrganization": {"reference": "Organization/999999"}},
        {"account": [{"reference": "Account/999999"}]},
        {"service": [{"reference": "Observation/999999"}]},
        {"service": [{"reference": "SupplyDelivery/999999"}]},
        {"partOf": [{"reference": "ChargeItem/999999"}]},
        {"productReference": {"reference": "Medication/999999"}},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=charge_item_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_unbuilt_references_are_stored_as_sent(client):
    extra = {
        "context": {"reference": "https://other.example.org/fhir/Encounter/1"},
        "enterer": {"identifier": {"system": "urn:p", "value": "P-1"}},
        "supportingInformation": [{"reference": "VisionPrescription/999999"}],
    }
    item = await create_charge_item(client, charge_item_body(**extra))
    data = (await client.get(f"{BASE}/{item}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    item = await create_charge_item(client, charge_item_body())
    xml = await client.get(f"{BASE}/{item}", headers={"Accept": "application/fhir+xml"})
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    item, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{item}", json={"quantity": {"value": 5}, "status": "billed"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["overrideReason"] == "Agreed tariff"  # untouched
    assert await _total(client, quantity="5") == 1
    assert await _total(client, quantity="2") == 0


async def test_patch_replaces_lists_and_null_clears(client):
    item, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{item}",
        json={
            "account": [],
            "service": [],
            "performer": [],
            "context": None,
            "priceOverride": None,
            "occurrencePeriod": None,
        },
    )
    assert resp.status_code == 200, resp.text
    assert not {"account", "service", "context", "priceOverride"} & set(resp.json())
    for name in (
        "account",
        "service",
        "performer-actor",
        "performer-function",
        "context",
        "price-override",
        "occurrence",
    ):
        found = await _total(client, _id=str(item), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    item = await create_charge_item(client, charge_item_body())
    resp = await client.patch(
        f"{BASE}/{item}", json={"context": {"reference": "Encounter/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "context" not in (await client.get(f"{BASE}/{item}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "billed"})
    assert resp.status_code == 404


async def test_delete(client):
    item, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{item}")).status_code == 204
    assert (await client.get(f"{BASE}/{item}")).status_code == 404
    assert await _total(client) == 1  # the parent charge item stays


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    item = await create_charge_item(client, charge_item_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{item}")).status_code == 404
    patched = await client.patch(f"{BASE}/{item}", json={"status": "billed"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{item}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["charge_item:read"])
    resp = await client.post(BASE + "/", json=charge_item_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": CHARGE_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=charge_item_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/700000")).status_code == 403
