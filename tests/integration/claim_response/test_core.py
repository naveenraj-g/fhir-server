"""Core ClaimResponse endpoint coverage.

The resource is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/claimresponse.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `status`, `type`, `use`, `patient`, `created`, `insurer` and `outcome`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.claim_response.conftest import RESPONSE_PERMS
from tests.integration.claim_response.support import (
    BASE,
    claim_body,
    claim_response_body,
    coverage_body,
    create_claim,
    create_coverage,
    create_organization,
    create_patient,
    create_practitioner,
    create_response,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=RESPONSE_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    location = await client.post("/api/fhir/v1/locations/", json={"name": "Clinic"})
    assert location.status_code == 201, location.text
    ids = {
        "patient": await create_patient(client),
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "location": int(location.json()["id"]),
        "claim": await create_claim(client, claim_body()),
        "coverage": await create_coverage(client, coverage_body()),
        "previous": await create_response(client, claim_response_body(status="draft")),
    }
    body = full_body(ids)
    return await create_response(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=claim_response_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "ClaimResponse"
    assert int(resp.json()["id"]) >= 180000


async def test_create_full_round_trip(client):
    response, body = await _full(client)
    data = (await client.get(f"{BASE}/{response}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ["active", "cancelled", "draft", "entered-in-error"])
async def test_every_status_round_trips(client, status):
    response = await create_response(client, claim_response_body(status=status))
    assert (await client.get(f"{BASE}/{response}")).json()["status"] == status
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize(
    ("element", "value"),
    [("status", "open"), ("use", "quote"), ("outcome", "done")],
)
async def test_unknown_codes_are_stored_but_not_indexed(client, element, value):
    """HL7's JSON schema lists no codes for these elements, so only the Java validator (which
    reads the value sets) rejects an unknown one; the enum column stays empty."""
    response = await create_response(client, claim_response_body(**{element: value}))
    assert (await client.get(f"{BASE}/{response}")).json()[element] == value
    assert await _total(client, **{element: value}) == 0
    assert await _total(client, **{f"{element}:missing": "true"}) == 1


@pytest.mark.parametrize(
    "missing",
    ["status", "type", "use", "patient", "created", "insurer", "outcome"],
)
async def test_required_elements(client, missing):
    body = claim_response_body()
    del body[missing]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"item": [{"itemSequence": 1}]},
        {"total": [{"amount": {"value": 1}}]},
        {"payment": {"type": {}}},
        {"insurance": [{"sequence": 1, "focal": True}]},
        {"error": [{}]},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=claim_response_body(**extra))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [{"outcome": o} for o in ("queued", "complete", "error", "partial")]
    + [{"use": u} for u in ("claim", "preauthorization", "predetermination")],
)
async def test_every_outcome_and_use_round_trips(client, extra):
    response = await create_response(client, claim_response_body(**extra))
    data = (await client.get(f"{BASE}/{response}")).json()
    assert {k: data[k] for k in extra} == extra
    assert await _total(client, **extra) == 1


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=claim_response_body(stauts="active"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"patient": {"reference": "Patient/999999"}},
        {"requestor": {"reference": "Practitioner/999999"}},
        {"request": {"reference": "Claim/999999"}},
        {"insurer": {"reference": "Organization/999999"}},
        {"communicationRequest": [{"reference": "CommunicationRequest/999999"}]},
        {
            "insurance": [
                {
                    "sequence": 1,
                    "focal": True,
                    "coverage": {"reference": "Coverage/999999"},
                }
            ]
        },
        {
            "insurance": [
                {
                    "sequence": 1,
                    "focal": True,
                    "coverage": {},
                    "claimResponse": {"reference": "ClaimResponse/999999"},
                }
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=claim_response_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_unbuilt_references_are_stored_as_sent(client):
    extra = {
        "requestor": {"reference": "https://other.example.org/fhir/Organization/1"},
        "request": {"identifier": {"system": "urn:r", "value": "R-1"}},
        "insurer": {"reference": "CatalogEntry/999999"},
    }
    response = await create_response(client, claim_response_body(**extra))
    data = (await client.get(f"{BASE}/{response}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    response = await create_response(client, claim_response_body())
    xml = await client.get(
        f"{BASE}/{response}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    response, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{response}", json={"status": "cancelled"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["created"] == "2026-01-20"  # untouched
    assert await _total(client, status="cancelled") == 1
    assert await _total(client, status="active") == 0


async def test_patch_replaces_lists_and_null_clears(client):
    response, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{response}",
        json={"identifier": [], "requestor": None, "payment": None, "item": []},
    )
    assert resp.status_code == 200, resp.text
    assert not {"identifier", "requestor", "payment", "item"} & set(resp.json())
    for name in ("identifier", "requestor", "payment-date"):
        found = await _total(client, _id=str(response), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    response = await create_response(client, claim_response_body())
    resp = await client.patch(
        f"{BASE}/{response}", json={"requestor": {"reference": "Practitioner/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "requestor" not in (await client.get(f"{BASE}/{response}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "active"})
    assert resp.status_code == 404


async def test_delete(client):
    response, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{response}")).status_code == 204
    assert (await client.get(f"{BASE}/{response}")).status_code == 404
    assert await _total(client) == 1  # the earlier response stays


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    response = await create_response(client, claim_response_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{response}")).status_code == 404
    patched = await client.patch(f"{BASE}/{response}", json={"status": "draft"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{response}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["claim_response:read"])
    resp = await client.post(BASE + "/", json=claim_response_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": RESPONSE_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (
        await client.post(BASE + "/", json=claim_response_body())
    ).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/180000")).status_code == 403
