"""Core DeviceUseStatement endpoint coverage.

DeviceUseStatement is stored content-based: the request body (genuine FHIR R4 JSON) is validated
and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters
are indexed (https://www.hl7.org/fhir/R4/deviceusestatement.html#search).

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
from tests.integration.device_use_statement.conftest import STATEMENT_PERMS
from tests.integration.device_use_statement.support import (
    API,
    BASE,
    create_device,
    create_patient,
    create_statement,
    full_body,
    statement_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=STATEMENT_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    ids = {
        "patient": await create_patient(client),
        "device": await create_device(client),
    }
    body = full_body(ids)
    return await create_statement(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=statement_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "DeviceUseStatement"
    assert int(resp.json()["id"]) >= 770000


async def test_create_full_round_trip(client):
    record, body = await _full(client)
    data = (await client.get(f"{BASE}/{record}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "status",
    ["active", "completed", "entered-in-error", "intended", "stopped", "on-hold"],
)
async def test_every_status_round_trips(client, status):
    record = await create_statement(client, statement_body(status=status))
    assert (await client.get(f"{BASE}/{record}")).json()["status"] == status


@pytest.mark.parametrize("element", ["status", "subject", "device"])
async def test_required_elements(client, element):
    body = statement_body()
    del body[element]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": "Patient/1"},
        {"identifier": "DUS-1"},
        {"basedOn": {"display": "x"}},
        {"bodySite": "left ear"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=statement_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=statement_body(stauts="active"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"basedOn": [{"reference": "ServiceRequest/999999"}]},
        {"subject": {"reference": "Patient/999999"}},
        {"derivedFrom": [{"reference": "Procedure/999999"}]},
        {"source": {"reference": "Practitioner/999999"}},
        {"device": {"reference": "Device/999999"}},
        {"reasonReference": [{"reference": "Condition/999999"}]},
        {"note": [{"text": "x", "authorReference": {"reference": "Patient/999999"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=statement_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_and_logical_references_are_stored_as_sent(client):
    extra = {
        "basedOn": [{"reference": "VisionPrescription/1"}],
        "source": {"identifier": {"system": "urn:p", "value": "P-1"}},
    }
    record = await create_statement(client, statement_body(**extra))
    data = (await client.get(f"{BASE}/{record}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_a_statement_is_checked(client):
    record = await create_statement(client, statement_body())
    body = {
        "target": [{"reference": f"DeviceUseStatement/{record}"}],
        "recorded": "2026-01-16T00:00:00Z",
        "agent": [{"who": {"display": "x"}}],
    }
    assert (await client.post(f"{API}/provenances/", json=body)).status_code == 201
    body["target"] = [{"reference": "DeviceUseStatement/999999"}]
    resp = await client.post(f"{API}/provenances/", json=body)
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    record = await create_statement(client, statement_body())
    xml = await client.get(
        f"{BASE}/{record}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    record, _ = await _full(client)
    other = await create_device(client)
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"status": "stopped", "device": {"reference": f"Device/{other}"}},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["bodySite"]  # untouched
    assert resp.json()["status"] == "stopped"
    assert await _total(client, device=str(other)) == 1


async def test_patch_null_clears(client):
    record, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{record}", json={"identifier": None})
    assert resp.status_code == 200, resp.text
    assert "identifier" not in resp.json()
    assert await _total(client, **{"identifier:missing": "true"}) == 1


async def test_patch_with_dangling_reference_writes_nothing(client):
    record = await create_statement(client, statement_body())
    resp = await client.patch(
        f"{BASE}/{record}", json={"device": {"reference": "Device/999999"}}
    )
    assert resp.status_code == 422, resp.text
    stored = (await client.get(f"{BASE}/{record}")).json()
    assert stored["device"] == statement_body()["device"]


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "stopped"})
    assert resp.status_code == 404


async def test_delete(client):
    record, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{record}")).status_code == 204
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    record = await create_statement(client, statement_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    patched = await client.patch(f"{BASE}/{record}", json={"status": "stopped"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["device_use_statement:read"])
    resp = await client.post(BASE + "/", json=statement_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": STATEMENT_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=statement_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/770000")).status_code == 403
