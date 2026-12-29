"""Core device endpoint coverage.

Device is stored content-based: the request body (genuine FHIR R4 Device JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/device.html#search).

This file holds create, read, patch, delete, auth (org-less token, missing scope, cross-org
isolation) and the existence checks on local references. Search lives in test_search.py.

R4 requires no Device element.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.helpers.device_definitions import seed_device_definitions
from tests.integration.device.conftest import DEVICE_PERMS
from tests.integration.device.support import (
    BASE,
    create_device,
    create_location,
    create_organization,
    create_patient,
    device_body,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=DEVICE_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    await seed_device_definitions(
        client
    )  # the body's `definition` is DeviceDefinition/1
    patient = await create_patient(client)
    organization = await create_organization(client)
    location = await create_location(client)
    body = full_body(patient, organization, location)
    return await create_device(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=device_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Device"
    assert int(resp.json()["id"]) >= 630000


async def test_create_full_round_trip(client):
    device, body = await _full(client)
    data = (await client.get(f"{BASE}/{device}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "status", ["active", "inactive", "entered-in-error", "unknown"]
)
async def test_every_status_round_trips(client, status):
    device = await create_device(client, device_body(status=status))
    assert (await client.get(f"{BASE}/{device}")).json()["status"] == status


async def test_create_ignores_server_managed_id_and_meta(client):
    body = device_body(id="999", meta={"lastUpdated": "2000-01-01T00:00:00Z"})
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    assert resp.json()["id"] != "999"
    assert not resp.json()["meta"]["lastUpdated"].startswith("2000")


async def test_bad_status_code_is_rejected(client):
    resp = await client.post(BASE + "/", json=device_body(status="broken"))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json={**device_body(), "model_number": "x"})
    assert resp.status_code == 422, resp.text


async def test_wrong_resource_type_is_rejected(client):
    resp = await client.post(BASE + "/", json={"resourceType": "Patient"})
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"patient": {"reference": "Patient/999999"}},
        {"owner": {"reference": "Organization/999999"}},
        {"location": {"reference": "Location/999999"}},
        {"parent": {"reference": "Device/999999"}},
        {"identifier": [{"value": "x", "assigner": {"reference": "Organization/9"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=device_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_parent_device_that_exists_is_accepted(client):
    parent = await create_device(client, device_body())
    await create_device(client, device_body(parent={"reference": f"Device/{parent}"}))


async def test_definition_is_a_checked_reference(client):
    """DeviceDefinition is a resource of this server: a made-up one is a 422, a real one is not."""
    resp = await client.post(
        BASE + "/",
        json=device_body(definition={"reference": "DeviceDefinition/999999"}),
    )
    assert resp.status_code == 422, resp.text
    await seed_device_definitions(client)
    ok = await client.post(
        BASE + "/", json=device_body(definition={"reference": "DeviceDefinition/1"})
    )
    assert ok.status_code == 201, ok.text


async def test_absolute_and_logical_references_are_stored_as_sent(client):
    body = device_body(
        definition={"reference": "https://other.example.org/fhir/DeviceDefinition/1"},
        patient={"reference": "https://other.example.org/fhir/Patient/1"},
        owner={"identifier": {"system": "urn:o", "value": "O-1"}},
    )
    device = await create_device(client, body)
    data = (await client.get(f"{BASE}/{device}")).json()
    assert data["patient"] == body["patient"] and data["owner"] == body["owner"]


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert missing.status_code == 404
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    device = await create_device(client, device_body())
    xml = await client.get(
        f"{BASE}/{device}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    device, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{device}", json={"status": "inactive", "manufacturer": "Beta"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["lotNumber"] == "LOT42"  # untouched
    assert await _total(client, status="inactive") == 1
    assert await _total(client, status="active") == 0
    assert await _total(client, manufacturer="acme") == 0
    assert await _total(client, manufacturer="beta") == 1


async def test_patch_replaces_lists_and_null_clears(client):
    device, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{device}",
        json={"udiCarrier": [], "type": None, "deviceName": [], "patient": None},
    )
    assert resp.status_code == 200, resp.text
    assert not {"udiCarrier", "type", "deviceName", "patient"} & set(resp.json())
    for params in (
        {"udi-di": "00844588003288"},
        {"type": "430033006"},
        {"device-name": "ward"},
    ):
        assert await _total(client, **params) == 0
    assert await _total(client, **{"patient:missing": "true"}) == 1


async def test_patch_with_dangling_reference_writes_nothing(client):
    device = await create_device(client, device_body(manufacturer="Acme"))
    resp = await client.patch(
        f"{BASE}/{device}", json={"location": {"reference": "Location/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "location" not in (await client.get(f"{BASE}/{device}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "active"})
    assert resp.status_code == 404


async def test_delete(client):
    device, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{device}")).status_code == 204
    assert (await client.get(f"{BASE}/{device}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    device = await create_device(client, device_body(status="active"))
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{device}")).status_code == 404
    patched = await client.patch(f"{BASE}/{device}", json={"status": "inactive"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{device}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["device:read"])
    resp = await client.post(BASE + "/", json=device_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": DEVICE_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=device_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/630000")).status_code == 403
