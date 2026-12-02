"""Core ImagingStudy endpoint coverage.

ImagingStudy is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/imagingstudy.html#search).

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
from tests.integration.imaging_study.conftest import STUDY_PERMS
from tests.integration.imaging_study.support import (
    API,
    BASE,
    create_encounter,
    create_endpoint,
    create_organization,
    create_patient,
    create_practitioner,
    create_service_request,
    create_study,
    encounter_body,
    full_body,
    observation_body,
    series,
    service_request_body,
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
    ids = {
        "patient": await create_patient(client),
        "encounter": await create_encounter(client, encounter_body()),
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "endpoint": await create_endpoint(client),
        "order": await create_service_request(client, service_request_body()),
    }
    body = full_body(ids)
    return await create_study(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=study_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "ImagingStudy"
    assert int(resp.json()["id"]) >= 750000


async def test_create_full_round_trip(client):
    study, body = await _full(client)
    data = (await client.get(f"{BASE}/{study}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "status",
    ["registered", "available", "cancelled", "entered-in-error", "unknown"],
)
async def test_every_status_round_trips(client, status):
    study = await create_study(client, study_body(status=status))
    assert (await client.get(f"{BASE}/{study}")).json()["status"] == status
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize("element", ["status", "subject"])
async def test_required_elements(client, element):
    body = study_body()
    del body[element]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"series": [{"uid": "1.2"}]},
        {"series": [series(performer=[{}])]},
        {"series": [series(instance=[{"uid": "1.2"}])]},
        {"subject": "Patient/1"},
        {"identifier": "STUDY-1"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=study_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_unknown_status_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=study_body(status="done"))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=study_body(stauts="available"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": {"reference": "Patient/999999"}},
        {"encounter": {"reference": "Encounter/999999"}},
        {"basedOn": [{"reference": "ServiceRequest/999999"}]},
        {"referrer": {"reference": "Practitioner/999999"}},
        {"interpreter": [{"reference": "Practitioner/999999"}]},
        {"endpoint": [{"reference": "Endpoint/999999"}]},
        {"location": {"reference": "Location/999999"}},
        {"reasonReference": [{"reference": "Condition/999999"}]},
        {"series": [series(endpoint=[{"reference": "Endpoint/999999"}])]},
        {"series": [series(specimen=[{"reference": "Specimen/999999"}])]},
        {
            "series": [
                series(performer=[{"actor": {"reference": "Organization/999999"}}])
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=study_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_unbuilt_absolute_and_logical_references_are_stored_as_sent(client):
    extra = {
        "reasonReference": [{"reference": "CatalogEntry/1"}],
        "referrer": {"identifier": {"system": "urn:p", "value": "P-1"}},
        "endpoint": [{"reference": "https://other.example.org/fhir/Endpoint/1"}],
    }
    study = await create_study(client, study_body(**extra))
    data = (await client.get(f"{BASE}/{study}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_an_imaging_study_is_checked(client):
    study = await create_study(client, study_body())
    ok = observation_body(derivedFrom=[{"reference": f"ImagingStudy/{study}"}])
    assert (await client.post(f"{API}/observations/", json=ok)).status_code == 201
    missing = observation_body(derivedFrom=[{"reference": "ImagingStudy/999999"}])
    resp = await client.post(f"{API}/observations/", json=missing)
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
        json={"status": "cancelled", "series": [series("9.9.9", "MR")]},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["description"] == "CT of the chest"  # untouched
    assert await _total(client, status="cancelled") == 1
    assert await _total(client, modality="MR") == 1
    assert await _total(client, modality="CT") == 0
    assert await _total(client, series="9.9.9") == 1
    assert await _total(client, instance="1.2.3.1.1") == 0


async def test_patch_null_clears(client):
    study, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{study}",
        json={
            "identifier": None,
            "encounter": None,
            "started": None,
            "basedOn": None,
            "referrer": None,
            "interpreter": None,
            "endpoint": None,
            "reasonCode": None,
            "series": None,
        },
    )
    assert resp.status_code == 200, resp.text
    assert not {"identifier", "series", "started"} & set(resp.json())
    for name in (
        "identifier",
        "encounter",
        "started",
        "basedon",
        "referrer",
        "interpreter",
        "endpoint",
        "reason",
        "series",
        "instance",
        "modality",
        "bodysite",
        "dicom-class",
        "performer",
    ):
        found = await _total(client, _id=str(study), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    study = await create_study(client, study_body())
    resp = await client.patch(
        f"{BASE}/{study}", json={"encounter": {"reference": "Encounter/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "encounter" not in (await client.get(f"{BASE}/{study}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "unknown"})
    assert resp.status_code == 404


async def test_delete(client):
    study, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{study}")).status_code == 204
    assert (await client.get(f"{BASE}/{study}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    study = await create_study(client, study_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{study}")).status_code == 404
    patched = await client.patch(f"{BASE}/{study}", json={"status": "unknown"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{study}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["imaging_study:read"])
    resp = await client.post(BASE + "/", json=study_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": STUDY_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=study_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/750000")).status_code == 403
