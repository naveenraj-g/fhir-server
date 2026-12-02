"""Core ResearchStudy endpoint coverage.

ResearchStudy is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/researchstudy.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `status`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.research_study.conftest import STUDY_PERMS
from tests.integration.research_study.support import (
    API,
    BASE,
    create_patient,
    create_study,
    create_targets,
    full_body,
    study_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=STUDY_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    body = full_body(await create_targets(client))
    return await create_study(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=study_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "ResearchStudy"
    assert int(resp.json()["id"]) >= 890000


async def test_create_full_round_trip(client):
    study, body = await _full(client)
    data = (await client.get(f"{BASE}/{study}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "status",
    [
        "active",
        "administratively-completed",
        "approved",
        "closed-to-accrual",
        "closed-to-accrual-and-intervention",
        "completed",
        "disapproved",
        "in-review",
        "temporarily-closed-to-accrual",
        "temporarily-closed-to-accrual-and-intervention",
        "withdrawn",
    ],
)
async def test_every_status_round_trips(client, status):
    study = await create_study(client, study_body(status=status))
    assert (await client.get(f"{BASE}/{study}")).json()["status"] == status
    assert await _total(client, status=status) == 1


async def test_status_is_required(client):
    body = study_body()
    del body["status"]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "open"},
        {"sponsor": "Organization/1"},
        {"site": {"reference": "Location/1"}},
        {"period": "2026"},
        {"category": {"text": "x"}},
        {"arm": [{"description": "no name"}]},
        {"objective": {"name": "x"}},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=study_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=study_body(titel="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"sponsor": {"reference": "Organization/999999"}},
        {"principalInvestigator": {"reference": "Practitioner/999999"}},
        {"principalInvestigator": {"reference": "PractitionerRole/999999"}},
        {"site": [{"reference": "Location/999999"}]},
        {"protocol": [{"reference": "PlanDefinition/999999"}]},
        {"partOf": [{"reference": "ResearchStudy/999999"}]},
        {"enrollment": [{"reference": "Group/999999"}]},
        {"identifier": [{"assigner": {"reference": "Organization/999999"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=study_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_logical_and_external_references_are_stored_as_sent(client):
    extra = {
        "sponsor": {"identifier": {"system": "urn:o", "value": "O-1"}},
        "site": [{"reference": "https://other.fhir-server.dev/fhir/Location/1"}],
    }
    study = await create_study(client, study_body(**extra))
    data = (await client.get(f"{BASE}/{study}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_a_study_is_checked(client):
    study = await create_study(client, study_body())
    patient = await create_patient(client)

    def condition(target: str) -> dict:
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": target}]}],
        }

    ok = await client.post(
        f"{API}/conditions/", json=condition(f"ResearchStudy/{study}")
    )
    assert ok.status_code == 201, ok.text
    resp = await client.post(
        f"{API}/conditions/", json=condition("ResearchStudy/999999")
    )
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    study = await create_study(client, study_body())
    xml = await client.get(
        f"{BASE}/{study}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    study, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{study}",
        json={"status": "completed", "title": "Renamed", "keyword": None},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["description"] == "Statin therapy outcomes"  # untouched
    assert await _total(client, status="completed") == 1
    assert await _total(client, status="active") == 1  # the part-of study, still active
    assert await _total(client, title="renamed") == 1
    assert await _total(client, title="statin") == 0
    assert await _total(client, _id=str(study), **{"keyword:missing": "true"}) == 1


async def test_patch_null_clears(client):
    study, _ = await _full(client)
    cleared = {
        "identifier": "identifier",
        "title": "title",
        "protocol": "protocol",
        "partOf": "partof",
        "category": "category",
        "focus": "focus",
        "keyword": "keyword",
        "location": "location",
        "period": "date",
        "sponsor": "sponsor",
        "principalInvestigator": "principalinvestigator",
        "site": "site",
    }
    resp = await client.patch(
        f"{BASE}/{study}", json={element: None for element in cleared}
    )
    assert resp.status_code == 200, resp.text
    assert not set(cleared) & set(resp.json())
    for name in cleared.values():
        found = await _total(client, _id=str(study), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    study = await create_study(client, study_body())
    resp = await client.patch(
        f"{BASE}/{study}", json={"site": [{"reference": "Location/999999"}]}
    )
    assert resp.status_code == 422, resp.text
    assert "site" not in (await client.get(f"{BASE}/{study}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "active"})
    assert resp.status_code == 404


async def test_delete(client):
    study, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{study}")).status_code == 204
    assert (await client.get(f"{BASE}/{study}")).status_code == 404


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    study = await create_study(client, study_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{study}")).status_code == 404
    patched = await client.patch(f"{BASE}/{study}", json={"status": "completed"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{study}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["research_study:read"])
    resp = await client.post(BASE + "/", json=study_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": STUDY_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=study_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/890000")).status_code == 403
