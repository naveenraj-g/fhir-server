"""Core AdverseEvent endpoint coverage.

AdverseEvent is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/adverseevent.html#search).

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
from tests.integration.adverse_event.conftest import EVENT_PERMS
from tests.integration.adverse_event.support import (
    API,
    BASE,
    condition_body,
    create_condition,
    create_event,
    create_location,
    create_medication,
    create_patient,
    create_practitioner,
    create_study,
    event_body,
    full_body,
    medication_body,
    study_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=EVENT_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    patient = await create_patient(client)
    ids = {
        "patient": patient,
        "practitioner": await create_practitioner(client),
        "location": await create_location(client),
        "condition": await create_condition(client, condition_body(patient)),
        "medication": await create_medication(client, medication_body()),
        "study": await create_study(client, study_body()),
    }
    body = full_body(ids)
    return await create_event(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=event_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "AdverseEvent"
    assert int(resp.json()["id"]) >= 830000


async def test_create_full_round_trip(client):
    record, body = await _full(client)
    data = (await client.get(f"{BASE}/{record}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("actuality", ["actual", "potential"])
async def test_every_actuality_round_trips(client, actuality):
    await create_event(client, event_body(actuality=actuality))
    assert await _total(client, actuality=actuality) == 1


@pytest.mark.parametrize("element", ["actuality", "subject"])
async def test_required_elements(client, element):
    body = event_body()
    del body[element]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"actuality": "maybe"},
        {"subject": "Patient/1"},
        {"category": {"text": "x"}},
        {"suspectEntity": [{"causality": []}]},
        {"identifier": "AE-1"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=event_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=event_body(actualty="actual"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": {"reference": "Patient/999999"}},
        {"encounter": {"reference": "Encounter/999999"}},
        {"recorder": {"reference": "Practitioner/999999"}},
        {"location": {"reference": "Location/999999"}},
        {"study": [{"reference": "ResearchStudy/999999"}]},
        {"resultingCondition": [{"reference": "Condition/999999"}]},
        {"suspectEntity": [{"instance": {"reference": "Medication/999999"}}]},
        {
            "suspectEntity": [
                {
                    "instance": {"display": "x"},
                    "causality": [{"author": {"reference": "Practitioner/999999"}}],
                }
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=event_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_unbuilt_references_are_stored_as_sent(client):
    extra = {
        "recorder": {"identifier": {"system": "urn:p", "value": "P-1"}},
    }
    record = await create_event(client, event_body(**extra))
    data = (await client.get(f"{BASE}/{record}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_an_adverse_event_is_checked(client):
    record = await create_event(client, event_body())
    practitioner = await create_practitioner(client)

    def provenance(target: str) -> dict:
        return {
            "target": [{"reference": target}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Practitioner/{practitioner}"}}],
        }

    ok = await client.post(
        f"{API}/provenances/", json=provenance(f"AdverseEvent/{record}")
    )
    assert ok.status_code == 201, ok.text
    resp = await client.post(
        f"{API}/provenances/", json=provenance("AdverseEvent/999999")
    )
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    record = await create_event(client, event_body())
    xml = await client.get(
        f"{BASE}/{record}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"actuality": "potential", "suspectEntity": None, "severity": None},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["outcome"]  # untouched
    assert await _total(client, actuality="potential") == 1
    assert await _total(client, actuality="actual") == 0
    assert await _total(client, **{"substance:missing": "true"}) == 1
    assert await _total(client, **{"severity:missing": "true"}) == 1


async def test_patch_null_clears(client):
    record, _ = await _full(client)
    elements = (
        "category",
        "event",
        "date",
        "resultingCondition",
        "location",
        "seriousness",
        "severity",
        "recorder",
        "suspectEntity",
        "study",
    )
    resp = await client.patch(f"{BASE}/{record}", json=dict.fromkeys(elements))
    assert resp.status_code == 200, resp.text
    assert not set(elements) & set(resp.json())
    for name in (
        "category",
        "event",
        "date",
        "resultingcondition",
        "location",
        "seriousness",
        "severity",
        "recorder",
        "substance",
        "study",
    ):
        found = await _total(client, _id=str(record), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    record = await create_event(client, event_body())
    resp = await client.patch(
        f"{BASE}/{record}", json={"location": {"reference": "Location/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "location" not in (await client.get(f"{BASE}/{record}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"actuality": "actual"})
    assert resp.status_code == 404


async def test_delete(client):
    record, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{record}")).status_code == 204
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    record = await create_event(client, event_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    patched = await client.patch(f"{BASE}/{record}", json={"actuality": "potential"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["adverse_event:read"])
    resp = await client.post(BASE + "/", json=event_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": EVENT_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=event_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/830000")).status_code == 403
