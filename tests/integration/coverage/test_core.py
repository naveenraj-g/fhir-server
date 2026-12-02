"""Core Coverage endpoint coverage.

Coverage is stored content-based: the request body (genuine FHIR R4 Coverage JSON) is validated
and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters
are indexed (https://www.hl7.org/fhir/R4/coverage.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `status`, `beneficiary` and `payor`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.coverage.conftest import COVERAGE_PERMS
from tests.integration.coverage.support import (
    API,
    BASE,
    coverage_body,
    create_coverage,
    create_organization,
    create_patient,
    create_related_person,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=COVERAGE_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    patient = await create_patient(client)
    related = await create_related_person(client, patient)
    organization = await create_organization(client)
    body = full_body(patient, related, organization)
    return await create_coverage(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=coverage_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Coverage"
    assert int(resp.json()["id"]) >= 240000


async def test_create_full_round_trip(client):
    coverage, body = await _full(client)
    data = (await client.get(f"{BASE}/{coverage}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ["active", "cancelled", "draft", "entered-in-error"])
async def test_every_status_round_trips(client, status):
    coverage = await create_coverage(client, coverage_body(status=status))
    assert (await client.get(f"{BASE}/{coverage}")).json()["status"] == status
    assert await _total(client, status=status) == 1


async def test_unknown_status_is_stored_but_not_indexed(client):
    """HL7's JSON schema lists no codes for this element, so only the Java validator (which
    reads the value set) rejects an unknown one; the enum column stays empty."""
    coverage = await create_coverage(client, coverage_body(status="ended"))
    assert (await client.get(f"{BASE}/{coverage}")).json()["status"] == "ended"
    assert await _total(client, status="ended") == 0
    assert await _total(client, **{"status:missing": "true"}) == 1


@pytest.mark.parametrize("missing", ["beneficiary", "payor"])
async def test_required_elements(client, missing):
    body = coverage_body()
    del body[missing]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


async def test_class_without_type_is_rejected(client):
    body = coverage_body(**{"class": [{"value": "x"}]})
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=coverage_body(stauts="active"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"beneficiary": {"reference": "Patient/999999"}},
        {"subscriber": {"reference": "RelatedPerson/999999"}},
        {"policyHolder": {"reference": "Organization/999999"}},
        {"payor": [{"reference": "Organization/999999"}]},
        {
            "identifier": [
                {"value": "x", "assigner": {"reference": "Organization/999999"}}
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=coverage_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_unbuilt_references_are_stored_as_sent(client):
    extra = {
        "payor": [
            {"reference": "https://other.example.org/fhir/Organization/1"},
            {"identifier": {"system": "urn:p", "value": "P-1"}},
        ],
        "contract": [{"reference": "CatalogEntry/999999"}],
    }
    coverage = await create_coverage(client, coverage_body(**extra))
    data = (await client.get(f"{BASE}/{coverage}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_other_resources_check_a_coverage_reference(client):
    coverage = await create_coverage(client, coverage_body())
    patient = await create_patient(client)
    body = {
        "status": "active",
        "intent": "order",
        "subject": {"reference": f"Patient/{patient}"},
        "insurance": [{"reference": f"Coverage/{coverage}"}],
    }
    ok = await client.post(f"{API}/service-requests/", json=body)
    assert ok.status_code == 201, ok.text
    body["insurance"] = [{"reference": "Coverage/999999"}]
    missing = await client.post(f"{API}/service-requests/", json=body)
    assert missing.status_code == 422, missing.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    coverage = await create_coverage(client, coverage_body())
    xml = await client.get(
        f"{BASE}/{coverage}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    coverage, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{coverage}", json={"status": "cancelled"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["dependent"] == "01"  # untouched
    assert await _total(client, status="cancelled") == 1
    assert await _total(client, status="active") == 0


async def test_patch_replaces_lists_and_null_clears(client):
    coverage, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{coverage}",
        json={"class": [], "identifier": [], "subscriber": None, "dependent": None},
    )
    assert resp.status_code == 200, resp.text
    assert not {"class", "identifier", "subscriber", "dependent"} & set(resp.json())
    for name in ("class-value", "class-type", "identifier", "subscriber", "dependent"):
        assert await _total(client, **{f"{name}:missing": "true"}) == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    coverage = await create_coverage(client, coverage_body())
    resp = await client.patch(
        f"{BASE}/{coverage}", json={"subscriber": {"reference": "Patient/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "subscriber" not in (await client.get(f"{BASE}/{coverage}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "active"})
    assert resp.status_code == 404


async def test_delete(client):
    coverage, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{coverage}")).status_code == 204
    assert (await client.get(f"{BASE}/{coverage}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    coverage = await create_coverage(client, coverage_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{coverage}")).status_code == 404
    patched = await client.patch(f"{BASE}/{coverage}", json={"status": "draft"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{coverage}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["coverage:read"])
    resp = await client.post(BASE + "/", json=coverage_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": COVERAGE_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=coverage_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/240000")).status_code == 403
