"""Core RequestGroup endpoint coverage.

RequestGroup is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/requestgroup.html#search).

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
from tests.integration.request_group.conftest import GROUP_PERMS
from tests.integration.request_group.support import (
    API,
    BASE,
    care_plan_body,
    create_encounter,
    create_group,
    create_patient,
    create_practitioner,
    encounter_body,
    full_body,
    group_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=GROUP_PERMS):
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
    return await create_group(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=group_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "RequestGroup"
    assert int(resp.json()["id"]) >= 800000


async def test_create_full_round_trip(client):
    record, body = await _full(client)
    data = (await client.get(f"{BASE}/{record}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "status",
    [
        "draft",
        "active",
        "on-hold",
        "revoked",
        "completed",
        "entered-in-error",
        "unknown",
    ],
)
async def test_every_status_round_trips(client, status):
    await create_group(client, group_body(status=status))
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize(
    "intent",
    [
        "proposal",
        "plan",
        "directive",
        "order",
        "original-order",
        "reflex-order",
        "filler-order",
        "instance-order",
        "option",
    ],
)
async def test_every_intent_round_trips(client, intent):
    await create_group(client, group_body(intent=intent))
    assert await _total(client, intent=intent) == 1


@pytest.mark.parametrize("priority", ["routine", "urgent", "asap", "stat"])
async def test_every_priority_round_trips(client, priority):
    await create_group(client, group_body(priority=priority))
    assert await _total(client, priority=priority) == 1


@pytest.mark.parametrize("element", ["status", "intent"])
async def test_required_elements(client, element):
    body = group_body()
    del body[element]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": "Patient/1"},
        {"identifier": "RG-1"},
        {"action": {"title": "x"}},
        {"code": "sepsis"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=group_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=group_body(stauts="active"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": {"reference": "Patient/999999"}},
        {"encounter": {"reference": "Encounter/999999"}},
        {"author": {"reference": "Practitioner/999999"}},
        {"replaces": [{"reference": "RequestGroup/999999"}]},
        {"action": [{"participant": [{"reference": "RelatedPerson/999999"}]}]},
        {
            "action": [
                {"action": [{"resource": {"reference": "ServiceRequest/999999"}}]}
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=group_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_canonical_references_are_stored_as_sent(client):
    extra = {
        "author": {"identifier": {"system": "urn:p", "value": "P-1"}},
        "instantiatesCanonical": [
            "https://fhir-server.dev/fhir/ActivityDefinition/missing"
        ],
    }
    record = await create_group(client, group_body(**extra))
    data = (await client.get(f"{BASE}/{record}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_a_request_group_is_checked(client):
    record = await create_group(client, group_body())
    patient = await create_patient(client)

    def plan(target: str) -> dict:
        return care_plan_body(patient, activity=[{"reference": {"reference": target}}])

    ok = await client.post(f"{API}/care-plans/", json=plan(f"RequestGroup/{record}"))
    assert ok.status_code == 201, ok.text
    resp = await client.post(f"{API}/care-plans/", json=plan("RequestGroup/999999"))
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    record = await create_group(client, group_body())
    xml = await client.get(
        f"{BASE}/{record}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}",
        json={"status": "completed", "priority": "routine", "action": None},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["note"]  # untouched
    assert await _total(client, status="completed") == 1
    assert await _total(client, priority="routine") == 1
    assert await _total(client, priority="urgent") == 0
    assert await _total(client, **{"participant:missing": "true"}) == 1


async def test_patch_null_clears(client):
    record, _ = await _full(client)
    elements = (
        "identifier",
        "instantiatesCanonical",
        "instantiatesUri",
        "groupIdentifier",
        "priority",
        "code",
        "subject",
        "encounter",
        "authoredOn",
        "author",
        "action",
    )
    resp = await client.patch(f"{BASE}/{record}", json=dict.fromkeys(elements))
    assert resp.status_code == 200, resp.text
    assert not set(elements) & set(resp.json())
    for name in (
        "identifier",
        "instantiates-canonical",
        "instantiates-uri",
        "group-identifier",
        "priority",
        "code",
        "subject",
        "patient",
        "encounter",
        "authored",
        "author",
        "participant",
    ):
        found = await _total(client, _id=str(record), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    record = await create_group(client, group_body())
    resp = await client.patch(
        f"{BASE}/{record}", json={"encounter": {"reference": "Encounter/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "encounter" not in (await client.get(f"{BASE}/{record}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "completed"})
    assert resp.status_code == 404


async def test_delete(client):
    record, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{record}")).status_code == 204
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    record = await create_group(client, group_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    patched = await client.patch(f"{BASE}/{record}", json={"status": "completed"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["request_group:read"])
    resp = await client.post(BASE + "/", json=group_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": GROUP_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=group_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/800000")).status_code == 403
