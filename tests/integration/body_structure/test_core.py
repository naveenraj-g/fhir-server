"""Core BodyStructure endpoint coverage.

BodyStructure is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/bodystructure.html#search).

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
from tests.integration.body_structure.conftest import BODY_PERMS
from tests.integration.body_structure.support import (
    API,
    BASE,
    body_structure_body,
    create_body_structure,
    create_patient,
    create_practitioner,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=BODY_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    ids = {
        "patient": await create_patient(client),
        "practitioner": await create_practitioner(client),
    }
    body = full_body(ids)
    return await create_body_structure(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=body_structure_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "BodyStructure"
    assert int(resp.json()["id"]) >= 850000


async def test_create_full_round_trip(client):
    record, body = await _full(client)
    data = (await client.get(f"{BASE}/{record}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


async def test_patient_is_required(client):
    body = body_structure_body()
    del body["patient"]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"patient": "Patient/1"},
        {"identifier": "BS-1"},
        {"morphology": "mass"},
        {"location": [{"text": "arm"}]},
        {"locationQualifier": {"text": "left"}},
        {"image": {"title": "x"}},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=body_structure_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=body_structure_body(morfology="mass"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"patient": {"reference": "Patient/999999"}},
        {"identifier": [{"assigner": {"reference": "Organization/999999"}}]},
        {
            "extension": [
                {
                    "url": "https://fhir-server.dev/fhir/StructureDefinition/seen-by",
                    "valueReference": {"reference": "Practitioner/999999"},
                }
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=body_structure_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_logical_references_are_stored_as_sent(client):
    extra = {"patient": {"identifier": {"system": "urn:p", "value": "P-1"}}}
    record = await create_body_structure(client, body_structure_body(**extra))
    data = (await client.get(f"{BASE}/{record}")).json()
    assert data["patient"] == extra["patient"]


async def test_a_reference_to_a_body_structure_is_checked(client):
    record = await create_body_structure(client, body_structure_body())
    patient = await create_patient(client)

    def condition(target: str) -> dict:
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": target}]}],
        }

    ok = await client.post(
        f"{API}/conditions/", json=condition(f"BodyStructure/{record}")
    )
    assert ok.status_code == 201, ok.text
    resp = await client.post(
        f"{API}/conditions/", json=condition("BodyStructure/999999")
    )
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    record = await create_body_structure(client, body_structure_body())
    xml = await client.get(
        f"{BASE}/{record}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"location": {"text": "Left knee"}, "identifier": None},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["description"] == "Mass below the shoulder"  # untouched
    assert await _total(client, **{"location:text": "left knee"}) == 1
    assert await _total(client, location="368209003") == 0
    assert await _total(client, morphology="4147007") == 1
    assert await _total(client, **{"identifier:missing": "true"}) == 1


async def test_patch_null_clears(client):
    record, _ = await _full(client)
    cleared = ("identifier", "morphology", "location")
    resp = await client.patch(f"{BASE}/{record}", json={name: None for name in cleared})
    assert resp.status_code == 200, resp.text
    assert not set(cleared) & set(resp.json())
    for name in cleared:
        found = await _total(client, _id=str(record), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    record = await create_body_structure(client, body_structure_body())
    before = (await client.get(f"{BASE}/{record}")).json()["patient"]
    resp = await client.patch(
        f"{BASE}/{record}", json={"patient": {"reference": "Patient/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert (await client.get(f"{BASE}/{record}")).json()["patient"] == before


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"active": False})
    assert resp.status_code == 404


async def test_delete(client):
    record, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{record}")).status_code == 204
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    record = await create_body_structure(client, body_structure_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    patched = await client.patch(f"{BASE}/{record}", json={"active": False})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["body_structure:read"])
    resp = await client.post(BASE + "/", json=body_structure_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": BODY_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (
        await client.post(BASE + "/", json=body_structure_body())
    ).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/850000")).status_code == 403
