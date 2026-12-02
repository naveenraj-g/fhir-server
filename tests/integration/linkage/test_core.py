"""Core Linkage endpoint coverage.

Linkage is stored content-based: the request body (genuine FHIR R4 JSON) is validated and stored
whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are indexed
(https://www.hl7.org/fhir/R4/linkage.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires at least one `item`, each with a `type` and a `resource`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.linkage.conftest import LINKAGE_PERMS
from tests.integration.linkage.support import (
    API,
    BASE,
    create_linkage,
    create_patient,
    create_targets,
    full_body,
    item,
    linkage_body,
)

TYPES = ("source", "alternate", "historical")


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that is not FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=LINKAGE_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    body = full_body(await create_targets(client))
    return await create_linkage(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=linkage_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Linkage"
    assert int(resp.json()["id"]) >= 950000


async def test_create_full_round_trip(client):
    linkage, body = await _full(client)
    data = (await client.get(f"{BASE}/{linkage}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("kind", TYPES)
async def test_every_item_type_round_trips(client, kind):
    patient = await create_patient(client)
    await create_linkage(
        client,
        linkage_body(item=[item(kind, {"reference": f"Patient/{patient}"})]),
    )
    assert await _total(client, item=f"Patient/{patient}") == 1
    assert await _total(client, source=f"Patient/{patient}") == (
        1 if kind == "source" else 0
    )


@pytest.mark.parametrize(
    "extra",
    [
        {"item": []},
        {"item": [{"type": "maybe", "resource": {"reference": "Patient/1"}}]},
        {"item": [{"type": "source"}]},
        {"item": [{"resource": {"reference": "Patient/1"}}]},
        {"item": {"type": "source", "resource": {"reference": "Patient/1"}}},
        {"author": [{"reference": "Practitioner/1"}]},
        {"active": "yes"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=linkage_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_item_is_required(client):
    body = linkage_body()
    del body["item"]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=linkage_body(topicName="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"author": {"reference": "Practitioner/999999"}},
        {"author": {"reference": "Organization/999999"}},
        {"item": [item("source", {"reference": "Patient/999999"})]},
        {"item": [item("alternate", {"reference": "Observation/999999"})]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=linkage_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_logical_and_external_references_are_stored_as_sent(client):
    extra = {
        "author": {"identifier": {"system": "urn:s", "value": "A-1"}},
        "item": [
            item(
                "source", {"reference": "https://other.fhir-server.dev/fhir/Patient/1"}
            ),
            item("alternate", {"reference": "CatalogEntry/1"}),  # not a resource here
        ],
    }
    linkage = await create_linkage(client, linkage_body(**extra))
    data = (await client.get(f"{BASE}/{linkage}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_linkage_can_point_at_another_linkage(client):
    first = await create_linkage(client, linkage_body())
    resp = await client.post(
        BASE + "/",
        json=linkage_body(item=[item("source", {"reference": f"Linkage/{first}"})]),
    )
    assert resp.status_code == 201, resp.text
    bad = await client.post(
        BASE + "/",
        json=linkage_body(item=[item("source", {"reference": "Linkage/999999"})]),
    )
    assert bad.status_code == 422, bad.text


async def test_a_reference_to_a_linkage_is_checked(client):
    linkage = await create_linkage(client, linkage_body())
    patient = await create_patient(client)

    def condition(target: str) -> dict:
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": target}]}],
        }

    ok = await client.post(f"{API}/conditions/", json=condition(f"Linkage/{linkage}"))
    assert ok.status_code == 201, ok.text
    resp = await client.post(f"{API}/conditions/", json=condition("Linkage/999999"))
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    linkage = await create_linkage(client, linkage_body())
    xml = await client.get(
        f"{BASE}/{linkage}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    linkage, _ = await _full(client)
    organization = (await client.get(f"{BASE}/{linkage}")).json()["item"][1]["resource"]
    resp = await client.patch(
        f"{BASE}/{linkage}",
        json={"active": False, "item": [item("source", organization)]},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["active"] is False
    assert resp.json()["author"]["reference"].startswith("Practitioner/")  # untouched
    assert await _total(client, source=organization["reference"]) == 1
    assert await _total(client, source="Patient/1") == 0


async def test_patch_null_clears_author(client):
    linkage, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{linkage}", json={"author": None})
    assert resp.status_code == 200, resp.text
    assert "author" not in resp.json()
    assert await _total(client, _id=str(linkage), **{"author:missing": "true"}) == 1


async def test_patch_with_dangling_reference_writes_nothing(client):
    linkage = await create_linkage(client, linkage_body())
    resp = await client.patch(
        f"{BASE}/{linkage}", json={"author": {"reference": "Practitioner/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "author" not in (await client.get(f"{BASE}/{linkage}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"active": True})
    assert resp.status_code == 404


async def test_delete(client):
    linkage, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{linkage}")).status_code == 204
    assert (await client.get(f"{BASE}/{linkage}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    linkage = await create_linkage(client, linkage_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{linkage}")).status_code == 404
    patched = await client.patch(f"{BASE}/{linkage}", json={"active": False})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{linkage}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["linkage:read"])
    resp = await client.post(BASE + "/", json=linkage_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": LINKAGE_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=linkage_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/950000")).status_code == 403
