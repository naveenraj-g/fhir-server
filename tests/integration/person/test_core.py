"""Core Person endpoint coverage.

Person is stored content-based: the request body (genuine FHIR R4 JSON) is validated and stored
whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/person.html#search).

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
from tests.integration.person.conftest import PERSON_PERMS
from tests.integration.person.support import (
    API,
    BASE,
    create_patient,
    create_person,
    create_targets,
    full_body,
    person_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=PERSON_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    body = full_body(await create_targets(client))
    return await create_person(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=person_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Person"
    assert int(resp.json()["id"]) >= 860000


async def test_create_full_round_trip(client):
    record, body = await _full(client)
    data = (await client.get(f"{BASE}/{record}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("gender", ["male", "female", "other", "unknown"])
async def test_every_gender_round_trips(client, gender):
    await create_person(client, person_body(gender=gender))
    assert await _total(client, gender=gender) == 1


@pytest.mark.parametrize(
    "extra",
    [
        {"gender": "m"},
        {"name": {"family": "x"}},
        {"identifier": "P-1"},
        {"birthDate": "yesterday"},
        {"managingOrganization": [{"display": "x"}]},
        {"link": [{"assurance": "level1"}]},
        {"link": [{"target": {"display": "x"}, "assurance": "level9"}]},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=person_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=person_body(sex="male"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"managingOrganization": {"reference": "Organization/999999"}},
        {"link": [{"target": {"reference": "Patient/999999"}}]},
        {"link": [{"target": {"reference": "Practitioner/999999"}}]},
        {"link": [{"target": {"reference": "RelatedPerson/999999"}}]},
        {"link": [{"target": {"reference": "Person/999999"}}]},
        {"identifier": [{"assigner": {"reference": "Organization/999999"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=person_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_logical_and_external_references_are_stored_as_sent(client):
    extra = {
        "managingOrganization": {"identifier": {"system": "urn:o", "value": "O-1"}},
        "link": [{"target": {"reference": "https://other.example.org/fhir/Patient/1"}}],
    }
    record = await create_person(client, person_body(**extra))
    data = (await client.get(f"{BASE}/{record}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_a_person_is_checked(client):
    record = await create_person(client, person_body())
    patient = await create_patient(client)

    def condition(target: str) -> dict:
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": target}]}],
        }

    ok = await client.post(f"{API}/conditions/", json=condition(f"Person/{record}"))
    assert ok.status_code == 201, ok.text
    resp = await client.post(f"{API}/conditions/", json=condition("Person/999999"))
    assert resp.status_code == 422, resp.text


async def test_a_person_has_no_user_link(client):
    resp = await client.post(BASE + "/", json=person_body(user_id="u-1"))
    # not a FHIR element: rejected, or at least never stored
    if resp.status_code == 201:
        assert "user_id" not in resp.json()
    else:
        assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    record = await create_person(client, person_body())
    xml = await client.get(
        f"{BASE}/{record}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"name": [{"family": "Windsor"}], "gender": "other", "link": None},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["birthDate"] == "1974-12-25"  # untouched
    assert await _total(client, name="windsor") == 1
    assert await _total(client, name="chalmers") == 0
    assert await _total(client, gender="other") == 1
    assert await _total(client, _id=str(record), **{"link:missing": "true"}) == 1


async def test_patch_null_clears(client):
    record, _ = await _full(client)
    cleared = {
        "identifier": "identifier",
        "telecom": "telecom",
        "address": "address",
        "birthDate": "birthdate",
        "gender": "gender",
        "managingOrganization": "organization",
    }
    resp = await client.patch(
        f"{BASE}/{record}", json={element: None for element in cleared}
    )
    assert resp.status_code == 200, resp.text
    assert not set(cleared) & set(resp.json())
    for name in cleared.values():
        found = await _total(client, _id=str(record), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    record = await create_person(client, person_body())
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"link": [{"target": {"reference": "Patient/999999"}}]},
    )
    assert resp.status_code == 422, resp.text
    assert "link" not in (await client.get(f"{BASE}/{record}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"active": False})
    assert resp.status_code == 404


async def test_delete(client):
    record, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{record}")).status_code == 204
    assert (await client.get(f"{BASE}/{record}")).status_code == 404


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    record = await create_person(client, person_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    patched = await client.patch(f"{BASE}/{record}", json={"active": False})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["person:read"])
    resp = await client.post(BASE + "/", json=person_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": PERSON_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=person_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/860000")).status_code == 403
