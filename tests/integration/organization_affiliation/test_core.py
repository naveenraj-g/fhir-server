"""Core OrganizationAffiliation endpoint coverage.

OrganizationAffiliation is stored content-based: the request body (genuine FHIR R4 JSON) is
validated and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search
parameters are indexed
(https://www.hl7.org/fhir/R4/organizationaffiliation.html#search).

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
from tests.integration.organization_affiliation.conftest import AFFILIATION_PERMS
from tests.integration.organization_affiliation.support import (
    API,
    BASE,
    affiliation_body,
    create_affiliation,
    create_patient,
    create_targets,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=AFFILIATION_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    body = full_body(await create_targets(client))
    return await create_affiliation(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=affiliation_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "OrganizationAffiliation"
    assert int(resp.json()["id"]) >= 870000


async def test_create_full_round_trip(client):
    record, body = await _full(client)
    data = (await client.get(f"{BASE}/{record}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "extra",
    [
        {"active": "yes"},
        {"period": "2026"},
        {"organization": "Organization/1"},
        {"network": {"display": "x"}},
        {"code": {"text": "provider"}},
        {"telecom": "555-9988"},
        {"identifier": "OA-1"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=affiliation_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=affiliation_body(role="provider"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"organization": {"reference": "Organization/999999"}},
        {"participatingOrganization": {"reference": "Organization/999999"}},
        {"network": [{"reference": "Organization/999999"}]},
        {"location": [{"reference": "Location/999999"}]},
        {"healthcareService": [{"reference": "HealthcareService/999999"}]},
        {"endpoint": [{"reference": "Endpoint/999999"}]},
        {"identifier": [{"assigner": {"reference": "Organization/999999"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=affiliation_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_logical_and_external_references_are_stored_as_sent(client):
    extra = {
        "organization": {"identifier": {"system": "urn:o", "value": "O-1"}},
        "network": [{"reference": "https://other.fhir-server.dev/fhir/Organization/1"}],
    }
    record = await create_affiliation(client, affiliation_body(**extra))
    data = (await client.get(f"{BASE}/{record}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_an_affiliation_is_checked(client):
    record = await create_affiliation(client, affiliation_body())
    patient = await create_patient(client)

    def condition(target: str) -> dict:
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": target}]}],
        }

    ok = await client.post(
        f"{API}/conditions/", json=condition(f"OrganizationAffiliation/{record}")
    )
    assert ok.status_code == 201, ok.text
    resp = await client.post(
        f"{API}/conditions/", json=condition("OrganizationAffiliation/999999")
    )
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    record = await create_affiliation(client, affiliation_body())
    xml = await client.get(
        f"{BASE}/{record}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}",
        json={
            "active": False,
            "code": [{"coding": [{"code": "payer"}]}],
            "network": None,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["period"]["start"] == "2026-01-01"  # untouched
    assert await _total(client, active="false") == 1
    assert await _total(client, active="true") == 0
    assert await _total(client, role="payer") == 1
    assert await _total(client, role="provider") == 0
    assert await _total(client, _id=str(record), **{"network:missing": "true"}) == 1


async def test_patch_null_clears(client):
    record, _ = await _full(client)
    cleared = {
        "identifier": "identifier",
        "period": "date",
        "organization": "primary-organization",
        "participatingOrganization": "participating-organization",
        "network": "network",
        "code": "role",
        "specialty": "specialty",
        "location": "location",
        "healthcareService": "service",
        "telecom": "telecom",
        "endpoint": "endpoint",
        "active": "active",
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
    record = await create_affiliation(client, affiliation_body())
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"location": [{"reference": "Location/999999"}]},
    )
    assert resp.status_code == 422, resp.text
    assert "location" not in (await client.get(f"{BASE}/{record}")).json()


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
    record = await create_affiliation(client, affiliation_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    patched = await client.patch(f"{BASE}/{record}", json={"active": False})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["organization_affiliation:read"])
    resp = await client.post(BASE + "/", json=affiliation_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": AFFILIATION_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=affiliation_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/870000")).status_code == 403
