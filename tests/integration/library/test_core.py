"""Core Library endpoint coverage.

Library is stored content-based: the request body (genuine FHIR R4 JSON) is validated and stored
whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/library.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `status` and `type`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.library.conftest import LIBRARY_PERMS
from tests.integration.library.support import (
    API,
    BASE,
    create_group,
    create_library,
    create_organization,
    create_patient,
    full_body,
    library_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=LIBRARY_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    body = full_body(
        {
            "organization": await create_organization(client),
            "group": await create_group(client),
        }
    )
    return await create_library(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=library_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Library"
    assert int(resp.json()["id"]) >= 880000


async def test_create_full_round_trip(client):
    library, body = await _full(client)
    data = (await client.get(f"{BASE}/{library}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ["draft", "active", "retired", "unknown"])
async def test_every_status_round_trips(client, status):
    library = await create_library(client, library_body(status=status))
    assert (await client.get(f"{BASE}/{library}")).json()["status"] == status
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize("missing", ["status", "type"])
async def test_required_elements(client, missing):
    body = library_body()
    del body[missing]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "live"},
        {"type": "logic-library"},
        {"content": {"contentType": "text/cql"}},
        {"relatedArtifact": [{"resource": "x"}]},
        {"experimental": "no"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=library_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=library_body(titel="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subjectReference": {"reference": "Group/999999"}},
        {"identifier": [{"assigner": {"reference": "Organization/999999"}}]},
        {
            "useContext": [
                {"code": {}, "valueReference": {"reference": "Organization/999999"}}
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=library_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_canonicals_and_external_references_are_stored_as_sent(client):
    extra = {
        # canonical strings, not Reference objects: stored as sent even when unresolved
        "relatedArtifact": [
            {"type": "depends-on", "resource": "Library/999999"},
            {
                "type": "composed-of",
                "resource": "https://other.fhir-server.dev/Library/x",
            },
        ],
        "subjectReference": {"identifier": {"system": "urn:g", "value": "G-1"}},
    }
    library = await create_library(client, library_body(**extra))
    data = (await client.get(f"{BASE}/{library}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_attachment_data_is_stored_as_sent(client):
    content = [{"contentType": "text/cql", "data": "bGlicmFyeSBB", "title": "A"}]
    library = await create_library(client, library_body(content=content))
    assert (await client.get(f"{BASE}/{library}")).json()["content"] == content


async def test_a_reference_to_a_library_is_checked(client):
    library = await create_library(client, library_body())
    patient = await create_patient(client)

    def condition(target: str) -> dict:
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": target}]}],
        }

    ok = await client.post(f"{API}/conditions/", json=condition(f"Library/{library}"))
    assert ok.status_code == 201, ok.text
    resp = await client.post(f"{API}/conditions/", json=condition("Library/999999"))
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    library = await create_library(client, library_body())
    xml = await client.get(
        f"{BASE}/{library}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    library, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{library}",
        json={"status": "retired", "name": "Renamed", "content": []},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "FHIR Helpers"  # untouched
    assert await _total(client, status="retired") == 1
    assert await _total(client, status="active") == 0
    assert await _total(client, name="renamed") == 1
    assert await _total(client, name="fhirhelpers") == 0
    assert await _total(client, **{"content-type": "text/cql"}) == 0


async def test_patch_replaces_lists_and_null_clears(client):
    library, _ = await _full(client)
    cleared = {
        "useContext": ["context", "context-type"],
        "jurisdiction": ["jurisdiction"],
        "identifier": ["identifier"],
        "topic": ["topic"],
        "relatedArtifact": ["depends-on", "predecessor"],
        "content": ["content-type"],
        "title": ["title"],
        "name": ["name"],
        "effectivePeriod": ["effective"],
    }
    resp = await client.patch(
        f"{BASE}/{library}",
        json={
            element: ([] if element in ("useContext", "relatedArtifact") else None)
            for element in cleared
        },
    )
    assert resp.status_code == 200, resp.text
    assert not set(cleared) & set(resp.json())
    for names in cleared.values():
        for name in names:
            found = await _total(client, **{f"{name}:missing": "true"})
            assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    library = await create_library(client, library_body())
    resp = await client.patch(
        f"{BASE}/{library}",
        json={"subjectReference": {"reference": "Group/999999"}},
    )
    assert resp.status_code == 422, resp.text
    assert "subjectReference" not in (await client.get(f"{BASE}/{library}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "active"})
    assert resp.status_code == 404


async def test_delete(client):
    library, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{library}")).status_code == 204
    assert (await client.get(f"{BASE}/{library}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    library = await create_library(client, library_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{library}")).status_code == 404
    patched = await client.patch(f"{BASE}/{library}", json={"status": "draft"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{library}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["library:read"])
    resp = await client.post(BASE + "/", json=library_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": LIBRARY_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=library_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/880000")).status_code == 403
