"""Core ResearchSubject endpoint coverage.

ResearchSubject is stored content-based: the request body (genuine FHIR R4 JSON) is validated
and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters
are indexed (https://www.hl7.org/fhir/R4/researchsubject.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `status`, `study` and `individual`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.research_subject.conftest import SUBJECT_PERMS
from tests.integration.research_subject.support import (
    API,
    BASE,
    create_patient,
    create_study,
    create_subject,
    full_body,
    study_body,
    subject_body,
)

STATUSES = (
    "candidate",
    "eligible",
    "follow-up",
    "ineligible",
    "not-registered",
    "off-study",
    "on-study",
    "on-study-intervention",
    "on-study-observation",
    "pending-on-study",
    "potential-candidate",
    "screening",
    "withdrawn",
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=SUBJECT_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    ids = {
        "study": await create_study(client, study_body()),
        "patient": await create_patient(client),
    }
    body = full_body(ids)
    return await create_subject(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=subject_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "ResearchSubject"
    assert int(resp.json()["id"]) >= 900000


async def test_create_full_round_trip(client):
    subject, body = await _full(client)
    data = (await client.get(f"{BASE}/{subject}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", STATUSES)
async def test_every_status_round_trips(client, status):
    subject = await create_subject(client, subject_body(status=status))
    assert (await client.get(f"{BASE}/{subject}")).json()["status"] == status
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize("element", ["status", "study", "individual"])
async def test_required_elements(client, element):
    body = subject_body()
    del body[element]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "enrolled"},
        {"study": "ResearchStudy/1"},
        {"individual": [{"display": "x"}]},
        {"period": "2026"},
        {"assignedArm": ["x"]},
        {"consent": "Consent/1"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=subject_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=subject_body(arm="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"study": {"reference": "ResearchStudy/999999"}},
        {"individual": {"reference": "Patient/999999"}},
        {"consent": {"reference": "Consent/999999"}},
        {"identifier": [{"assigner": {"reference": "Organization/999999"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=subject_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_logical_references_are_stored_as_sent(client):
    extra = {
        "study": {"identifier": {"system": "urn:s", "value": "S-1"}},
        "individual": {"identifier": {"system": "urn:p", "value": "P-1"}},
    }
    subject = await create_subject(client, subject_body(**extra))
    data = (await client.get(f"{BASE}/{subject}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_a_subject_is_checked(client):
    subject = await create_subject(client, subject_body())
    patient = await create_patient(client)

    def condition(target: str) -> dict:
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": target}]}],
        }

    ok = await client.post(
        f"{API}/conditions/", json=condition(f"ResearchSubject/{subject}")
    )
    assert ok.status_code == 201, ok.text
    resp = await client.post(
        f"{API}/conditions/", json=condition("ResearchSubject/999999")
    )
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    subject = await create_subject(client, subject_body())
    xml = await client.get(
        f"{BASE}/{subject}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    subject, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{subject}", json={"status": "off-study", "identifier": None}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["assignedArm"] == "Treatment"  # untouched
    assert await _total(client, status="off-study") == 1
    assert await _total(client, status="on-study") == 0
    assert await _total(client, _id=str(subject), **{"identifier:missing": "true"}) == 1


async def test_patch_null_clears(client):
    subject, _ = await _full(client)
    cleared = {"identifier": "identifier", "period": "date"}
    resp = await client.patch(
        f"{BASE}/{subject}", json={element: None for element in cleared}
    )
    assert resp.status_code == 200, resp.text
    assert not set(cleared) & set(resp.json())
    for name in cleared.values():
        found = await _total(client, _id=str(subject), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    subject = await create_subject(client, subject_body())
    before = (await client.get(f"{BASE}/{subject}")).json()["study"]
    resp = await client.patch(
        f"{BASE}/{subject}",
        json={"study": {"reference": "ResearchStudy/999999"}},
    )
    assert resp.status_code == 422, resp.text
    assert (await client.get(f"{BASE}/{subject}")).json()["study"] == before


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "screening"})
    assert resp.status_code == 404


async def test_delete(client):
    subject, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{subject}")).status_code == 204
    assert (await client.get(f"{BASE}/{subject}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    subject = await create_subject(client, subject_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{subject}")).status_code == 404
    patched = await client.patch(f"{BASE}/{subject}", json={"status": "screening"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{subject}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["research_subject:read"])
    resp = await client.post(BASE + "/", json=subject_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": SUBJECT_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=subject_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/900000")).status_code == 403
