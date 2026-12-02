"""Core provenance endpoint coverage.

Provenance is stored content-based: the request body (genuine FHIR R4 Provenance JSON) is
validated and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search
parameters are indexed (https://www.hl7.org/fhir/R4/provenance.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `target`, `recorded` and `agent.who`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.provenance.conftest import PROVENANCE_PERMS
from tests.integration.provenance.support import (
    BASE,
    create_location,
    create_organization,
    create_patient,
    create_practitioner,
    create_provenance,
    full_body,
    provenance_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=PROVENANCE_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    patient = await create_patient(client)
    practitioner = await create_practitioner(client)
    organization = await create_organization(client)
    location = await create_location(client)
    body = full_body(patient, practitioner, organization, location)
    return await create_provenance(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=provenance_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Provenance"
    assert int(resp.json()["id"]) >= 270000


async def test_create_full_round_trip(client):
    provenance, body = await _full(client)
    data = (await client.get(f"{BASE}/{provenance}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("missing", ["target", "recorded", "agent"])
async def test_required_elements(client, missing):
    body = provenance_body()
    del body[missing]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


async def test_create_ignores_server_managed_id_and_meta(client):
    body = provenance_body(id="999", meta={"lastUpdated": "2000-01-01T00:00:00Z"})
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    assert resp.json()["id"] != "999"
    assert not resp.json()["meta"]["lastUpdated"].startswith("2000")


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=provenance_body(targetz="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"target": [{"reference": "Patient/999999"}]},
        {"target": [{"reference": "Observation/999999/_history/2"}]},
        {"agent": [{"who": {"reference": "Practitioner/999999"}}]},
        {"location": {"reference": "Location/999999"}},
        {"entity": [{"role": "source", "what": {"reference": "Provenance/999999"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=provenance_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_unbuilt_references_are_stored_as_sent(client):
    target = [
        {"reference": "https://other.example.org/fhir/Patient/1"},
        {"identifier": {"system": "urn:t", "value": "T-1"}},
        {"reference": "CatalogEntry/999999"},
    ]
    provenance = await create_provenance(client, provenance_body(target))
    assert (await client.get(f"{BASE}/{provenance}")).json()["target"] == target


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    provenance = await create_provenance(client, provenance_body())
    xml = await client.get(
        f"{BASE}/{provenance}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    provenance, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{provenance}", json={"recorded": "2027-03-01T00:00:00Z"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["activity"] == {"text": "update"}  # untouched
    assert await _total(client, recorded="2027") == 1
    assert await _total(client, recorded="2026") == 0


async def test_patch_replaces_lists_and_null_clears(client):
    provenance, _ = await _full(client)
    other = [{"reference": "https://other.example.org/fhir/Patient/9"}]
    resp = await client.patch(
        f"{BASE}/{provenance}",
        json={"target": other, "entity": [], "signature": [], "location": None},
    )
    assert resp.status_code == 200, resp.text
    assert not {"entity", "signature", "location"} & set(resp.json())
    assert await _total(client, **{"patient:missing": "true"}) == 1
    for name in ("entity", "location", "signature-type"):
        assert await _total(client, **{f"{name}:missing": "true"}) == 1


async def test_patch_with_dangling_reference_writes_nothing(client):
    provenance = await create_provenance(client, provenance_body())
    resp = await client.patch(
        f"{BASE}/{provenance}", json={"target": [{"reference": "Patient/999999"}]}
    )
    assert resp.status_code == 422, resp.text
    data = (await client.get(f"{BASE}/{provenance}")).json()
    assert data["target"] == provenance_body()["target"]


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={})
    assert resp.status_code == 404


async def test_delete(client):
    provenance, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{provenance}")).status_code == 204
    assert (await client.get(f"{BASE}/{provenance}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    patient = await create_patient(client)
    target = [{"reference": f"Patient/{patient}"}]
    provenance = await create_provenance(client, provenance_body(target))
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{provenance}")).status_code == 404
    assert (await client.delete(f"{BASE}/{provenance}")).status_code == 404
    assert await _total(client) == 0
    # another organization's patient cannot be a target either
    resp = await client.post(BASE + "/", json=provenance_body(target))
    assert resp.status_code == 422


async def test_missing_scope_is_403(client):
    _as_user(permissions=["provenance:read"])
    resp = await client.post(BASE + "/", json=provenance_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": PROVENANCE_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=provenance_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/270000")).status_code == 403
