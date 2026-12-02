"""Core SupplyDelivery endpoint coverage.

SupplyDelivery is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/supplydelivery.html#search).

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
from tests.integration.supply_delivery.conftest import DELIVERY_PERMS
from tests.integration.supply_delivery.support import (
    API,
    BASE,
    create_delivery,
    create_location,
    create_organization,
    create_patient,
    create_practitioner,
    create_supply,
    delivery_body,
    full_body,
    supply_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=DELIVERY_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    ids = {
        "patient": await create_patient(client),
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "location": await create_location(client),
    }
    body = full_body(ids)
    return await create_delivery(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=delivery_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "SupplyDelivery"
    assert int(resp.json()["id"]) >= 820000


async def test_create_full_round_trip(client):
    record, body = await _full(client)
    data = (await client.get(f"{BASE}/{record}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "status", ["in-progress", "completed", "abandoned", "entered-in-error"]
)
async def test_every_status_round_trips(client, status):
    await create_delivery(client, delivery_body(status=status))
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "active"},
        {"patient": "Patient/1"},
        {"receiver": {"reference": "Practitioner/1"}},
        {"suppliedItem": "gauze"},
        {"identifier": "SD-1"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=delivery_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=delivery_body(stauts="completed"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"patient": {"reference": "Patient/999999"}},
        {"supplier": {"reference": "Organization/999999"}},
        {"receiver": [{"reference": "Practitioner/999999"}]},
        {"destination": {"reference": "Location/999999"}},
        {"basedOn": [{"reference": "SupplyRequest/999999"}]},
        {"partOf": [{"reference": "SupplyDelivery/999999"}]},
        {"suppliedItem": {"itemReference": {"reference": "Medication/999999"}}},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=delivery_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_references_to_a_request_and_to_unbuilt_types(client):
    request = await create_supply(client, supply_body())
    extra = {
        "basedOn": [{"reference": f"SupplyRequest/{request}"}],
        "partOf": [{"reference": "CatalogEntry/999999"}],
        "supplier": {"identifier": {"system": "urn:o", "value": "O-1"}},
        "destination": {"reference": "https://other.example.org/fhir/Location/1"},
    }
    record = await create_delivery(client, delivery_body(**extra))
    data = (await client.get(f"{BASE}/{record}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_a_supply_delivery_is_checked(client):
    record = await create_delivery(client, delivery_body())
    ok = delivery_body(partOf=[{"reference": f"SupplyDelivery/{record}"}])
    assert (await client.post(BASE + "/", json=ok)).status_code == 201
    practitioner = await create_practitioner(client)
    provenance = {
        "target": [{"reference": "SupplyDelivery/999999"}],
        "recorded": "2026-01-16T00:00:00Z",
        "agent": [{"who": {"reference": f"Practitioner/{practitioner}"}}],
    }
    resp = await client.post(f"{API}/provenances/", json=provenance)
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    record = await create_delivery(client, delivery_body())
    xml = await client.get(
        f"{BASE}/{record}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}", json={"status": "abandoned", "receiver": None}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["suppliedItem"]  # untouched
    assert await _total(client, status="abandoned") == 1
    assert await _total(client, status="completed") == 0
    assert await _total(client, **{"receiver:missing": "true"}) == 1


async def test_patch_null_clears(client):
    record, _ = await _full(client)
    elements = ("identifier", "status", "patient", "supplier", "receiver")
    resp = await client.patch(f"{BASE}/{record}", json=dict.fromkeys(elements))
    assert resp.status_code == 200, resp.text
    assert not set(elements) & set(resp.json())
    for name in elements:
        found = await _total(client, _id=str(record), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    record = await create_delivery(client, delivery_body())
    resp = await client.patch(
        f"{BASE}/{record}", json={"patient": {"reference": "Patient/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "patient" not in (await client.get(f"{BASE}/{record}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "completed"})
    assert resp.status_code == 404


async def test_delete(client):
    record, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{record}")).status_code == 204
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    record = await create_delivery(client, delivery_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    patched = await client.patch(f"{BASE}/{record}", json={"status": "completed"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["supply_delivery:read"])
    resp = await client.post(BASE + "/", json=delivery_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": DELIVERY_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=delivery_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/820000")).status_code == 403
