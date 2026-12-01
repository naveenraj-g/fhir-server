"""Core Media endpoint coverage.

Media is stored content-based: the request body (genuine FHIR R4 JSON) is validated and stored
whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are indexed
(https://www.hl7.org/fhir/R4/media.html#search).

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
from tests.integration.media.conftest import MEDIA_PERMS
from tests.integration.media.support import (
    API,
    BASE,
    create_encounter,
    create_media,
    create_organization,
    create_patient,
    create_practitioner,
    create_service_request,
    encounter_body,
    full_body,
    media_body,
    observation_body,
    service_request_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=MEDIA_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    ids = {
        "patient": await create_patient(client),
        "encounter": await create_encounter(client, encounter_body()),
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "order": await create_service_request(client, service_request_body()),
    }
    body = full_body(ids)
    return await create_media(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=media_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Media"
    assert int(resp.json()["id"]) >= 760000


async def test_create_full_round_trip(client):
    media, body = await _full(client)
    data = (await client.get(f"{BASE}/{media}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "status",
    [
        "preparation",
        "in-progress",
        "not-done",
        "on-hold",
        "stopped",
        "completed",
        "entered-in-error",
        "unknown",
    ],
)
async def test_every_status_round_trips(client, status):
    media = await create_media(client, media_body(status=status))
    assert (await client.get(f"{BASE}/{media}")).json()["status"] == status
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize("element", ["status", "content"])
async def test_required_elements(client, element):
    body = media_body()
    del body[element]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"content": "photo.jpg"},
        {"subject": "Patient/1"},
        {"identifier": "MEDIA-1"},
        {"height": 0},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=media_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=media_body(stauts="completed"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"basedOn": [{"reference": "ServiceRequest/999999"}]},
        {"partOf": [{"reference": "Procedure/999999"}]},
        {"subject": {"reference": "Patient/999999"}},
        {"encounter": {"reference": "Encounter/999999"}},
        {"operator": {"reference": "Practitioner/999999"}},
        {"device": {"reference": "Device/999999"}},
        {"note": [{"text": "x", "authorReference": {"reference": "Patient/999999"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=media_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_unbuilt_absolute_and_logical_references_are_stored_as_sent(client):
    extra = {
        "device": {"reference": "VisionPrescription/1"},
        "operator": {"identifier": {"system": "urn:p", "value": "P-1"}},
        "subject": {"reference": "https://other.example.org/fhir/Patient/1"},
    }
    media = await create_media(client, media_body(**extra))
    data = (await client.get(f"{BASE}/{media}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_a_media_is_checked(client):
    media = await create_media(client, media_body())
    ok = observation_body(derivedFrom=[{"reference": f"Media/{media}"}])
    assert (await client.post(f"{API}/observations/", json=ok)).status_code == 201
    missing = observation_body(derivedFrom=[{"reference": "Media/999999"}])
    resp = await client.post(f"{API}/observations/", json=missing)
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    media = await create_media(client, media_body())
    xml = await client.get(
        f"{BASE}/{media}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    media, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{media}",
        json={
            "status": "entered-in-error",
            "createdDateTime": None,
            "createdPeriod": {"start": "2027-01-01", "end": "2027-01-02"},
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["deviceName"] == "Ward camera"  # untouched
    assert await _total(client, status="entered-in-error") == 1
    assert await _total(client, created="2027") == 1
    assert await _total(client, created="2026") == 0


async def test_patch_null_clears(client):
    media, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{media}",
        json=dict.fromkeys(
            (
                "identifier",
                "basedOn",
                "type",
                "modality",
                "view",
                "subject",
                "encounter",
                "createdDateTime",
                "operator",
                "bodySite",
                "device",
            )
        ),
    )
    assert resp.status_code == 200, resp.text
    assert not {"identifier", "subject", "type"} & set(resp.json())
    for name in (
        "identifier",
        "based-on",
        "type",
        "modality",
        "view",
        "subject",
        "encounter",
        "created",
        "operator",
        "site",
        "device",
    ):
        found = await _total(client, _id=str(media), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    media = await create_media(client, media_body())
    resp = await client.patch(
        f"{BASE}/{media}", json={"encounter": {"reference": "Encounter/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "encounter" not in (await client.get(f"{BASE}/{media}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "unknown"})
    assert resp.status_code == 404


async def test_delete(client):
    media, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{media}")).status_code == 204
    assert (await client.get(f"{BASE}/{media}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    media = await create_media(client, media_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{media}")).status_code == 404
    patched = await client.patch(f"{BASE}/{media}", json={"status": "unknown"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{media}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["media:read"])
    resp = await client.post(BASE + "/", json=media_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": MEDIA_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=media_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/760000")).status_code == 403
