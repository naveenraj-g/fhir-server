"""Core composition endpoint coverage.

Composition is stored content-based: the request body (genuine FHIR R4 Composition JSON) is
validated and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search
parameters are indexed (https://www.hl7.org/fhir/R4/composition.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `status`, `type`, `date`, `author` and `title`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.composition.conftest import COMPOSITION_PERMS
from tests.integration.composition.support import (
    BASE,
    composition_body,
    create_composition,
    create_encounter,
    create_organization,
    create_patient,
    create_practitioner,
    encounter_body,
    full_body,
    narrative,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=COMPOSITION_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    patient = await create_patient(client)
    encounter = await create_encounter(
        client, encounter_body(subject={"reference": f"Patient/{patient}"})
    )
    practitioner = await create_practitioner(client)
    organization = await create_organization(client)
    body = full_body(patient, encounter, practitioner, organization)
    return await create_composition(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=composition_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Composition"
    assert int(resp.json()["id"]) >= 650000


async def test_create_full_round_trip(client):
    composition, body = await _full(client)
    data = (await client.get(f"{BASE}/{composition}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "status", ["preliminary", "final", "amended", "entered-in-error"]
)
async def test_every_status_round_trips(client, status):
    composition = await create_composition(client, composition_body(status=status))
    data = (await client.get(f"{BASE}/{composition}")).json()
    assert data["status"] == status


@pytest.mark.parametrize("missing", ["status", "type", "date", "author", "title"])
async def test_required_elements(client, missing):
    body = composition_body()
    del body[missing]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


async def test_bad_status_is_rejected(client):
    resp = await client.post(BASE + "/", json=composition_body(status="done"))
    assert resp.status_code == 422, resp.text


async def test_unknown_confidentiality_is_stored_but_not_indexed(client):
    """HL7's JSON schema lists no codes for this element, so only the Java validator (which
    reads the value set) rejects an unknown one; the enum column stays empty."""
    composition = await create_composition(
        client, composition_body(confidentiality="Z")
    )
    data = (await client.get(f"{BASE}/{composition}")).json()
    assert data["confidentiality"] == "Z"
    assert await _total(client, confidentiality="Z") == 0
    assert await _total(client, **{"confidentiality:missing": "true"}) == 1


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=composition_body(titel="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": {"reference": "Patient/999999"}},
        {"encounter": {"reference": "Encounter/999999"}},
        {"author": [{"reference": "Practitioner/999999"}]},
        {"custodian": {"reference": "Organization/999999"}},
        {
            "relatesTo": [
                {"code": "replaces", "targetReference": {"reference": "Composition/9"}}
            ]
        },
        {
            "section": [
                {"title": "a", "section": [{"entry": [{"reference": "Observation/9"}]}]}
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=composition_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_unbuilt_references_are_stored_as_sent(client):
    entry = [
        {"reference": "https://other.example.org/fhir/Observation/1"},
        {"identifier": {"system": "urn:e", "value": "E-1"}},
        {"reference": "CatalogEntry/999999"},
    ]
    section = [{"title": "a", "text": narrative("x"), "entry": entry}]
    composition = await create_composition(client, composition_body(section=section))
    data = (await client.get(f"{BASE}/{composition}")).json()
    assert data["section"] == section


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    composition = await create_composition(client, composition_body())
    xml = await client.get(
        f"{BASE}/{composition}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    composition, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{composition}", json={"status": "amended"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "Discharge summary"  # untouched
    assert await _total(client, status="amended") == 1
    assert await _total(client, status="final") == 0


async def test_patch_replaces_lists_and_null_clears(client):
    composition, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{composition}",
        json={"section": [], "event": [], "relatesTo": [], "subject": None},
    )
    assert resp.status_code == 200, resp.text
    assert not {"section", "event", "relatesTo", "subject"} & set(resp.json())
    for name in ("section", "entry", "period", "context", "related-id", "subject"):
        assert await _total(client, **{f"{name}:missing": "true"}) == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    composition = await create_composition(client, composition_body())
    resp = await client.patch(
        f"{BASE}/{composition}", json={"subject": {"reference": "Patient/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "subject" not in (await client.get(f"{BASE}/{composition}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "final"})
    assert resp.status_code == 404


async def test_delete(client):
    composition, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{composition}")).status_code == 204
    assert (await client.get(f"{BASE}/{composition}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    composition = await create_composition(client, composition_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{composition}")).status_code == 404
    patched = await client.patch(f"{BASE}/{composition}", json={"status": "amended"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{composition}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["composition:read"])
    resp = await client.post(BASE + "/", json=composition_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": COMPOSITION_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=composition_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/650000")).status_code == 403
