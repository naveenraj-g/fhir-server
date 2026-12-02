"""Core Contract endpoint coverage.

Contract is stored content-based: the request body (genuine FHIR R4 JSON) is validated and stored
whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are indexed
(https://www.hl7.org/fhir/R4/contract.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires no top-level element.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.contract.conftest import CONTRACT_PERMS
from tests.integration.contract.support import (
    API,
    BASE,
    contract_body,
    create_contract,
    create_patient,
    create_targets,
    full_body,
)

STATUSES = (
    "amended",
    "appended",
    "cancelled",
    "disputed",
    "entered-in-error",
    "executable",
    "executed",
    "negotiable",
    "offered",
    "policy",
    "rejected",
    "renewed",
    "revoked",
    "resolved",
    "terminated",
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that is not FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=CONTRACT_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    body = full_body(await create_targets(client))
    return await create_contract(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=contract_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Contract"
    assert int(resp.json()["id"]) >= 940000


async def test_create_full_round_trip(client):
    contract, body = await _full(client)
    data = (await client.get(f"{BASE}/{contract}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", STATUSES)
async def test_every_status_round_trips(client, status):
    await create_contract(client, contract_body(status=status))
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": {"reference": "Patient/1"}},
        {"authority": {"reference": "Organization/1"}},
        {"signer": [{"type": {"code": "x"}}]},
        {"instantiatesUri": 5},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=contract_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_an_unknown_status_is_not_caught_by_the_native_validator(client):
    """HL7's JSON schema lists no codes for `status`, so an unknown one is stored as sent and
    simply has no `status` index value: only the `java_validator` backend rejects it."""
    contract = await create_contract(client, contract_body(status="signed"))
    data = (await client.get(f"{BASE}/{contract}")).json()
    assert data["status"] == "signed"
    assert await _total(client, _id=str(contract), status="signed") == 0
    assert await _total(client, _id=str(contract), **{"status:missing": "true"}) == 1


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=contract_body(topicName="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": [{"reference": "Patient/999999"}]},
        {"authority": [{"reference": "Organization/999999"}]},
        {"domain": [{"reference": "Location/999999"}]},
        {"author": {"reference": "Practitioner/999999"}},
        {"instantiatesCanonical": {"reference": "Contract/999999"}},
        {"relevantHistory": [{"reference": "Provenance/999999"}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=contract_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_a_dangling_signer_is_rejected(client):
    party = {"reference": "Patient/999999"}
    body = contract_body(
        signer=[
            {
                "type": {"code": "1.2.840.10065.1.12.1.1"},
                "party": party,
                "signature": [
                    {
                        "type": [{"code": "x"}],
                        "when": "2026-01-01T00:00:00Z",
                        "who": party,
                    }
                ],
            }
        ]
    )
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


async def test_logical_and_external_references_are_stored_as_sent(client):
    extra = {
        "subject": [{"identifier": {"system": "urn:s", "value": "S-1"}}],
        "authority": [
            {"reference": "https://other.fhir-server.dev/fhir/Organization/1"}
        ],
        "instantiatesCanonical": {
            "reference": "https://other.fhir-server.dev/Contract/1"
        },
    }
    contract = await create_contract(client, contract_body(**extra))
    data = (await client.get(f"{BASE}/{contract}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_contract_can_name_another_contract(client):
    first = await create_contract(client, contract_body())
    resp = await client.post(
        BASE + "/",
        json=contract_body(instantiatesCanonical={"reference": f"Contract/{first}"}),
    )
    assert resp.status_code == 201, resp.text


async def test_a_reference_to_a_contract_is_checked(client):
    contract = await create_contract(client, contract_body())

    def coverage(target: str) -> dict:
        return {
            "resourceType": "Coverage",
            "status": "active",
            "beneficiary": {"type": "Patient", "display": "Someone"},
            "payor": [{"type": "Organization", "display": "Payer"}],
            "contract": [{"reference": target}],
        }

    ok = await client.post(f"{API}/coverages/", json=coverage(f"Contract/{contract}"))
    assert ok.status_code == 201, ok.text
    resp = await client.post(f"{API}/coverages/", json=coverage("Contract/999999"))
    assert resp.status_code == 422, resp.text


async def test_a_contract_can_be_the_subject_of_a_condition_detail(client):
    contract = await create_contract(client, contract_body())
    patient = await create_patient(client)
    resp = await client.post(
        f"{API}/conditions/",
        json={
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": f"Contract/{contract}"}]}],
        },
    )
    assert resp.status_code == 201, resp.text
    bad = await client.post(
        f"{API}/conditions/",
        json={
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": "Contract/999999"}]}],
        },
    )
    assert bad.status_code == 422, bad.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    contract = await create_contract(client, contract_body())
    xml = await client.get(
        f"{BASE}/{contract}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    contract, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{contract}",
        json={
            "status": "executed",
            "url": "https://fhir-server.dev/contract/other",
            "authority": None,
            "signer": None,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "Service agreement"  # untouched
    assert await _total(client, status="executed") == 1
    assert await _total(client, status="executable") == 0
    assert await _total(client, url="https://fhir-server.dev/contract/other") == 1
    assert await _total(client, url="https://fhir-server.dev/contract/standard") == 0
    assert await _total(client, _id=str(contract), **{"authority:missing": "true"}) == 1
    assert await _total(client, _id=str(contract), **{"signer:missing": "true"}) == 1


async def test_patch_null_clears(client):
    contract, _ = await _full(client)
    cleared = {
        "identifier": "identifier",
        "url": "url",
        "instantiatesUri": "instantiates",
        "issued": "issued",
        "subject": "subject",
        "authority": "authority",
        "domain": "domain",
        "signer": "signer",
    }
    resp = await client.patch(
        f"{BASE}/{contract}", json={element: None for element in cleared}
    )
    assert resp.status_code == 200, resp.text
    assert not set(cleared) & set(resp.json())
    for name in cleared.values():
        found = await _total(client, _id=str(contract), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    contract = await create_contract(client, contract_body())
    resp = await client.patch(
        f"{BASE}/{contract}", json={"authority": [{"reference": "Organization/999999"}]}
    )
    assert resp.status_code == 422, resp.text
    assert "authority" not in (await client.get(f"{BASE}/{contract}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"title": "x"})
    assert resp.status_code == 404


async def test_delete(client):
    contract, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{contract}")).status_code == 204
    assert (await client.get(f"{BASE}/{contract}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    contract = await create_contract(client, contract_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{contract}")).status_code == 404
    patched = await client.patch(f"{BASE}/{contract}", json={"title": "x"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{contract}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["contract:read"])
    resp = await client.post(BASE + "/", json=contract_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": CONTRACT_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=contract_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/940000")).status_code == 403
