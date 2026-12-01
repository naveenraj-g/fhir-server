"""Core VisionPrescription endpoint coverage.

VisionPrescription is stored content-based: the request body (genuine FHIR R4 JSON) is validated
and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters
are indexed (https://www.hl7.org/fhir/R4/visionprescription.html#search).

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
from tests.integration.vision_prescription.conftest import VISION_PERMS
from tests.integration.vision_prescription.support import (
    API,
    BASE,
    care_plan_body,
    create_encounter,
    create_patient,
    create_practitioner,
    create_prescription,
    encounter_body,
    full_body,
    prescription_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=VISION_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    ids = {
        "patient": await create_patient(client),
        "encounter": await create_encounter(client, encounter_body()),
        "practitioner": await create_practitioner(client),
    }
    body = full_body(ids)
    return await create_prescription(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=prescription_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "VisionPrescription"
    assert int(resp.json()["id"]) >= 840000


async def test_create_full_round_trip(client):
    record, body = await _full(client)
    data = (await client.get(f"{BASE}/{record}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ["active", "cancelled", "draft", "entered-in-error"])
async def test_every_status_round_trips(client, status):
    await create_prescription(client, prescription_body(status=status))
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize("element", ["patient", "prescriber", "lensSpecification"])
async def test_required_elements(client, element):
    body = prescription_body()
    del body[element]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"patient": "Patient/1"},
        {"identifier": "VP-1"},
        {"lensSpecification": [{"eye": "right"}]},
        {"lensSpecification": {"eye": "right"}},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=prescription_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_unknown_status_is_stored_but_not_indexed(client, native_validation):
    """HL7's JSON schema lists no codes for `status`, so only the Java validator backend
    rejects an unknown one; the native check stores it and `status` never matches it."""
    record = await create_prescription(client, prescription_body(status="completed"))
    assert (await client.get(f"{BASE}/{record}")).json()["status"] == "completed"
    assert await _total(client, status="completed") == 0
    assert await _total(client, **{"status:missing": "true"}) == 1


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=prescription_body(stauts="active"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"patient": {"reference": "Patient/999999"}},
        {"encounter": {"reference": "Encounter/999999"}},
        {"prescriber": {"reference": "PractitionerRole/999999"}},
        {
            "lensSpecification": [
                {
                    "product": {"text": "lens"},
                    "eye": "left",
                    "note": [
                        {
                            "text": "x",
                            "authorReference": {"reference": "Practitioner/999999"},
                        }
                    ],
                }
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=prescription_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_logical_references_are_stored_as_sent(client):
    extra = {"prescriber": {"identifier": {"system": "urn:p", "value": "P-1"}}}
    record = await create_prescription(client, prescription_body(**extra))
    data = (await client.get(f"{BASE}/{record}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_a_prescription_is_checked(client):
    record = await create_prescription(client, prescription_body())
    patient = await create_patient(client)

    def plan(target: str) -> dict:
        return care_plan_body(patient, activity=[{"reference": {"reference": target}}])

    ok = await client.post(
        f"{API}/care-plans/", json=plan(f"VisionPrescription/{record}")
    )
    assert ok.status_code == 201, ok.text
    resp = await client.post(
        f"{API}/care-plans/", json=plan("VisionPrescription/999999")
    )
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    record = await create_prescription(client, prescription_body())
    xml = await client.get(
        f"{BASE}/{record}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}", json={"status": "cancelled", "identifier": None}
    )
    assert resp.status_code == 200, resp.text
    assert len(resp.json()["lensSpecification"]) == 2  # untouched
    assert await _total(client, status="cancelled") == 1
    assert await _total(client, status="active") == 0
    assert await _total(client, **{"identifier:missing": "true"}) == 1


async def test_patch_null_clears(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}", json={"identifier": None, "encounter": None}
    )
    assert resp.status_code == 200, resp.text
    assert not {"identifier", "encounter"} & set(resp.json())
    for name in ("identifier", "encounter"):
        found = await _total(client, _id=str(record), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    record = await create_prescription(client, prescription_body())
    resp = await client.patch(
        f"{BASE}/{record}", json={"encounter": {"reference": "Encounter/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "encounter" not in (await client.get(f"{BASE}/{record}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "cancelled"})
    assert resp.status_code == 404


async def test_delete(client):
    record, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{record}")).status_code == 204
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    record = await create_prescription(client, prescription_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    patched = await client.patch(f"{BASE}/{record}", json={"status": "cancelled"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["vision_prescription:read"])
    resp = await client.post(BASE + "/", json=prescription_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": VISION_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=prescription_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/840000")).status_code == 403
