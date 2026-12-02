"""Core Basic endpoint coverage.

Basic is stored content-based: the request body (genuine FHIR R4 JSON) is validated and stored
whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are indexed
(https://www.hl7.org/fhir/R4/basic.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires only `code`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.basic.conftest import BASIC_PERMS
from tests.integration.basic.support import (
    API,
    BASE,
    basic_body,
    code,
    create_basic,
    create_patient,
    create_targets,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that is not FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=BASIC_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    body = full_body(await create_targets(client))
    return await create_basic(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=basic_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Basic"
    assert int(resp.json()["id"]) >= 960000


async def test_create_full_round_trip(client):
    basic, body = await _full(client)
    data = (await client.get(f"{BASE}/{basic}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


async def test_text_only_code_is_stored(client):
    body = basic_body(code={"text": "Anything at all"})
    basic = await create_basic(client, body)
    assert (await client.get(f"{BASE}/{basic}")).json()["code"] == body["code"]


@pytest.mark.parametrize(
    "extra",
    [
        {"code": "referral"},
        {"identifier": {"system": "urn:s", "value": "1"}},
        {"subject": [{"reference": "Patient/1"}]},
        {"author": [{"reference": "Practitioner/1"}]},
        {"created": 20260116},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=basic_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_code_is_required(client):
    body = basic_body()
    del body["code"]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=basic_body(topicName="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": {"reference": "Patient/999999"}},
        {"subject": {"reference": "Observation/999999"}},
        {"author": {"reference": "Practitioner/999999"}},
        {"author": {"reference": "Organization/999999"}},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=basic_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_logical_and_external_references_are_stored_as_sent(client):
    extra = {
        "subject": {"reference": "CatalogEntry/1"},  # not a resource here
        "author": {"identifier": {"system": "urn:s", "value": "A-1"}},
    }
    basic = await create_basic(client, basic_body(**extra))
    data = (await client.get(f"{BASE}/{basic}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_basic_can_be_the_subject_of_another(client):
    first = await create_basic(client, basic_body())
    resp = await client.post(
        BASE + "/", json=basic_body(subject={"reference": f"Basic/{first}"})
    )
    assert resp.status_code == 201, resp.text
    bad = await client.post(
        BASE + "/", json=basic_body(subject={"reference": "Basic/999999"})
    )
    assert bad.status_code == 422, bad.text


async def test_a_reference_to_a_basic_is_checked(client):
    basic = await create_basic(client, basic_body())
    patient = await create_patient(client)

    def condition(target: str) -> dict:
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": target}]}],
        }

    ok = await client.post(f"{API}/conditions/", json=condition(f"Basic/{basic}"))
    assert ok.status_code == 201, ok.text
    resp = await client.post(f"{API}/conditions/", json=condition("Basic/999999"))
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    basic = await create_basic(client, basic_body())
    xml = await client.get(
        f"{BASE}/{basic}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    basic, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{basic}",
        json={"code": code("conflict"), "created": "2026-03-01"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["code"] == code("conflict")
    assert resp.json()["author"]["reference"].startswith("Practitioner/")  # untouched
    assert await _total(client, code="conflict") == 1
    assert await _total(client, code="referral") == 0
    assert await _total(client, created="2026-03-01") == 1
    assert await _total(client, created="2026-01-16") == 0


async def test_patch_null_clears_subject_and_author(client):
    basic, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{basic}", json={"subject": None, "author": None})
    assert resp.status_code == 200, resp.text
    assert "subject" not in resp.json() and "author" not in resp.json()
    one = {"_id": str(basic)}
    assert await _total(client, **one, **{"subject:missing": "true"}) == 1
    assert await _total(client, **one, **{"author:missing": "true"}) == 1


async def test_patch_with_dangling_reference_writes_nothing(client):
    basic = await create_basic(client, basic_body())
    resp = await client.patch(
        f"{BASE}/{basic}", json={"author": {"reference": "Practitioner/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "author" not in (await client.get(f"{BASE}/{basic}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"created": "2026-03-01"})
    assert resp.status_code == 404


async def test_delete(client):
    basic, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{basic}")).status_code == 204
    assert (await client.get(f"{BASE}/{basic}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    basic = await create_basic(client, basic_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{basic}")).status_code == 404
    patched = await client.patch(f"{BASE}/{basic}", json={"created": "2026-03-01"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{basic}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["basic:read"])
    resp = await client.post(BASE + "/", json=basic_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": BASIC_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=basic_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/960000")).status_code == 403
