"""Core DeviceDefinition endpoint coverage.

DeviceDefinition is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/devicedefinition.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires no top-level element.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.device_definition.conftest import DEFINITION_PERMS
from tests.integration.device_definition.support import (
    API,
    BASE,
    create_definition,
    create_device,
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
    ids = {
        "organization": await create_organization(client),
        "parent": await create_definition(client, definition_body()),
    }
    body = full_body(ids)
    return await create_definition(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=definition_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "DeviceDefinition"
    assert int(resp.json()["id"]) >= 970000


async def test_create_full_round_trip(client):
    record, body = await _full(client)
    data = (await client.get(f"{BASE}/{record}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "name_type",
    [
        "udi-label-name",
        "user-friendly-name",
        "patient-reported-name",
        "manufacturer-name",
        "model-name",
        "other",
    ],
)
async def test_every_device_name_type_round_trips(client, name_type):
    body = definition_body(deviceName=[{"name": "Pump", "type": name_type}])
    record = await create_definition(client, body)
    data = (await client.get(f"{BASE}/{record}")).json()
    assert data["deviceName"] == [{"name": "Pump", "type": name_type}]


async def test_manufacturer_can_be_a_string(client):
    record = await create_definition(
        client, definition_body(manufacturerString="Acme Medical")
    )
    data = (await client.get(f"{BASE}/{record}")).json()
    assert data["manufacturerString"] == "Acme Medical"


@pytest.mark.parametrize(
    ("label", "extra"),
    [
        (
            "name type outside the closed list",
            {"deviceName": [{"name": "x", "type": "nickname"}]},
        ),
        ("name without a type", {"deviceName": [{"name": "x"}]}),
        ("name without a name", {"deviceName": [{"type": "other"}]}),
        (
            "udi without an issuer",
            {
                "udiDeviceIdentifier": [
                    {"deviceIdentifier": "1", "jurisdiction": "urn:j"}
                ]
            },
        ),
        (
            "udi without a jurisdiction",
            {"udiDeviceIdentifier": [{"deviceIdentifier": "1", "issuer": "urn:i"}]},
        ),
        (
            "capability without a type",
            {"capability": [{"description": [{"text": "x"}]}]},
        ),
        ("property without a type", {"property": [{"valueQuantity": [{"value": 1}]}]}),
        ("material without a substance", {"material": [{"alternate": True}]}),
        ("specialization without a systemType", {"specialization": [{"version": "1"}]}),
        ("identifier as a string", {"identifier": "DD-1"}),
        ("type as a string", {"type": "Infusion pump"}),
        ("version as a string", {"version": "2.1"}),
        ("parentDevice as a string", {"parentDevice": "DeviceDefinition/1"}),
    ],
)
async def test_bad_values_are_rejected(client, label, extra):
    resp = await client.post(BASE + "/", json=definition_body(**extra))
    assert resp.status_code == 422, (label, resp.text)


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=definition_body(colour="green"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"parentDevice": {"reference": "DeviceDefinition/999999"}},
        {"owner": {"reference": "Organization/999999"}},
        {"manufacturerReference": {"reference": "Organization/999999"}},
        {"identifier": [{"assigner": {"reference": "Organization/999999"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=definition_body(**extra))
    assert resp.status_code == 422, resp.text
    assert "does not exist" in resp.text


async def test_absolute_and_logical_references_are_stored_as_sent(client):
    extra = {
        "owner": {"reference": "https://other.example.org/fhir/Organization/1"},
        "parentDevice": {"identifier": {"system": "urn:d", "value": "D-1"}},
    }
    record = await create_definition(client, definition_body(**extra))
    data = (await client.get(f"{BASE}/{record}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_device_definition_reference_is_checked_from_a_device(client):
    """`Device.definition` names a DeviceDefinition: a real one is accepted, a made-up one is a
    422 (a DeviceDefinition is a resource of this server now)."""
    record = await create_definition(client, definition_body())
    device = await create_device(
        client, definition={"reference": f"DeviceDefinition/{record}"}
    )
    data = (await client.get(f"{API}/devices/{device}")).json()
    assert data["definition"] == {"reference": f"DeviceDefinition/{record}"}
    resp = await client.post(
        f"{API}/devices/", json={"definition": {"reference": "DeviceDefinition/999999"}}
    )
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    record = await create_definition(client, definition_body())
    xml = await client.get(
        f"{BASE}/{record}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


def _concept(code: str) -> dict:
    return {"coding": [{"system": "urn:kind", "code": code}]}


async def test_patch_updates_document_and_index(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"modelNumber": "IP-300", "type": _concept("pump-v2")},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["modelNumber"] == "IP-300"
    assert resp.json()["url"].endswith("ip-200")  # untouched
    assert await _total(client, type="pump-v2") == 1
    assert await _total(client, type="705428008") == 0


async def test_patch_null_and_empty_list_clear(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"identifier": [], "type": None, "parentDevice": None},
    )
    assert resp.status_code == 200, resp.text
    for name in ("identifier", "type", "parentDevice"):
        assert name not in resp.json()
    for name in ("identifier", "type", "parent"):
        assert await _total(client, **{f"{name}:missing": "true"}) == 2, name


async def test_patch_replaces_a_list_wholesale(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"deviceName": [{"name": "Only name", "type": "other"}]},
    )
    assert resp.json()["deviceName"] == [{"name": "Only name", "type": "other"}]


async def test_patch_with_dangling_reference_writes_nothing(client):
    record = await create_definition(client, definition_body())
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"parentDevice": {"reference": "DeviceDefinition/999999"}},
    )
    assert resp.status_code == 422, resp.text
    assert "parentDevice" not in (await client.get(f"{BASE}/{record}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"modelNumber": "x"})
    assert resp.status_code == 404


async def test_delete(client):
    record, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{record}")).status_code == 204
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    assert await _total(client, _id=str(record)) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    record = await create_definition(client, definition_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    patched = await client.patch(f"{BASE}/{record}", json={"modelNumber": "x"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


async def test_a_definition_in_another_org_is_not_a_valid_parent(client):
    parent = await create_definition(client, definition_body())
    _as_user(org_id="org-other")
    resp = await client.post(
        BASE + "/",
        json=definition_body(parentDevice={"reference": f"DeviceDefinition/{parent}"}),
    )
    assert resp.status_code == 422, resp.text


async def test_missing_scope_is_403(client):
    _as_user(permissions=["device_definition:read"])
    resp = await client.post(BASE + "/", json=definition_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": DEFINITION_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=definition_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/970000")).status_code == 403
