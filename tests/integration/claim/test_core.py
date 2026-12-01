"""Core Claim endpoint coverage.

Claim is stored content-based: the request body (genuine FHIR R4 Claim JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/claim.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `status`, `type`, `use`, `patient`, `created`, `provider`,
`priority` and `insurance`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.claim.conftest import CLAIM_PERMS
from tests.integration.claim.support import (
    BASE,
    claim_body,
    coverage_body,
    create_claim,
    create_coverage,
    create_device,
    create_encounter,
    create_location,
    create_organization,
    create_patient,
    create_practitioner,
    encounter_body,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=CLAIM_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    patient = await create_patient(client)
    ids = {
        "patient": patient,
        "practitioner": await create_practitioner(client),
        "organization": await create_organization(client),
        "location": await create_location(client),
        "encounter": await create_encounter(
            client, encounter_body(subject={"reference": f"Patient/{patient}"})
        ),
        "device": await create_device(client),
        "coverage": await create_coverage(client, coverage_body()),
        "claim": await create_claim(client, claim_body(status="cancelled")),
    }
    body = full_body(ids)
    return await create_claim(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=claim_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Claim"
    assert int(resp.json()["id"]) >= 170000


async def test_create_full_round_trip(client):
    claim, body = await _full(client)
    data = (await client.get(f"{BASE}/{claim}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "extra",
    [{"status": s} for s in ("active", "cancelled", "draft", "entered-in-error")]
    + [{"use": u} for u in ("claim", "preauthorization", "predetermination")],
)
async def test_every_code_round_trips(client, extra):
    claim = await create_claim(client, claim_body(**extra))
    data = (await client.get(f"{BASE}/{claim}")).json()
    assert {k: data[k] for k in extra} == extra
    assert await _total(client, **extra) == 1


async def test_unknown_status_is_stored_but_not_indexed(client):
    """HL7's JSON schema lists no codes for this element, so only the Java validator (which
    reads the value set) rejects an unknown one; the enum column stays empty."""
    claim = await create_claim(client, claim_body(status="open"))
    assert (await client.get(f"{BASE}/{claim}")).json()["status"] == "open"
    assert await _total(client, status="open") == 0
    assert await _total(client, **{"status:missing": "true"}) == 1


@pytest.mark.parametrize(
    "missing",
    [
        "status",
        "type",
        "use",
        "patient",
        "created",
        "provider",
        "priority",
        "insurance",
    ],
)
async def test_required_elements(client, missing):
    body = claim_body()
    del body[missing]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"use": "quote"},
        {"item": [{"sequence": 1}]},
        {"insurance": [{"sequence": 1, "focal": True}]},
        {"careTeam": [{"sequence": 1}]},
        {"payee": {}, "supportingInfo": [{"sequence": 1}]},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=claim_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=claim_body(stauts="active"))
    assert resp.status_code == 422, resp.text


def _item(**extra) -> list:
    return [{"sequence": 1, "productOrService": {"text": "x"}, **extra}]


@pytest.mark.parametrize(
    "extra",
    [
        {"patient": {"reference": "Patient/999999"}},
        {"provider": {"reference": "Organization/999999"}},
        {"enterer": {"reference": "Practitioner/999999"}},
        {"facility": {"reference": "Location/999999"}},
        {"related": [{"claim": {"reference": "Claim/999999"}}]},
        {"payee": {"type": {}, "party": {"reference": "RelatedPerson/999999"}}},
        {
            "insurance": [
                {
                    "sequence": 1,
                    "focal": True,
                    "coverage": {"reference": "Coverage/999999"},
                }
            ]
        },
        {"item": _item(encounter=[{"reference": "Encounter/999999"}])},
        {
            "item": _item(
                detail=[
                    {
                        "sequence": 1,
                        "productOrService": {},
                        "udi": [{"reference": "Device/999999"}],
                    }
                ]
            )
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=claim_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_unbuilt_references_are_stored_as_sent(client):
    extra = {
        "provider": {"reference": "https://other.example.org/fhir/Organization/1"},
        "enterer": {"identifier": {"system": "urn:p", "value": "P-1"}},
        "prescription": {"reference": "VisionPrescription/999999"},
    }
    claim = await create_claim(client, claim_body(**extra))
    data = (await client.get(f"{BASE}/{claim}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    claim = await create_claim(client, claim_body())
    xml = await client.get(
        f"{BASE}/{claim}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    claim, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{claim}", json={"use": "preauthorization"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["created"] == "2026-01-16"  # untouched
    assert await _total(client, use="preauthorization") == 1
    assert await _total(client, use="claim") == 1  # the earlier claim it relates to


async def test_patch_replaces_lists_and_null_clears(client):
    claim, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{claim}",
        json={"item": [], "careTeam": [], "procedure": [], "payee": None},
    )
    assert resp.status_code == 200, resp.text
    assert not {"item", "careTeam", "procedure", "payee"} & set(resp.json())
    for name in (
        "care-team",
        "encounter",
        "item-udi",
        "detail-udi",
        "subdetail-udi",
        "procedure-udi",
        "payee",
    ):
        found = await _total(client, _id=str(claim), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    claim = await create_claim(client, claim_body())
    resp = await client.patch(
        f"{BASE}/{claim}", json={"facility": {"reference": "Location/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "facility" not in (await client.get(f"{BASE}/{claim}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "active"})
    assert resp.status_code == 404


async def test_delete(client):
    claim, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{claim}")).status_code == 204
    assert (await client.get(f"{BASE}/{claim}")).status_code == 404
    assert await _total(client) == 1  # the related claim stays


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    claim = await create_claim(client, claim_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{claim}")).status_code == 404
    patched = await client.patch(f"{BASE}/{claim}", json={"status": "draft"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{claim}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["claim:read"])
    resp = await client.post(BASE + "/", json=claim_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": CLAIM_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=claim_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/170000")).status_code == 403
