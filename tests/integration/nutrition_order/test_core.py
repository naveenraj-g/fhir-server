"""Core NutritionOrder endpoint coverage.

NutritionOrder is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/nutritionorder.html#search).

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
from tests.integration.nutrition_order.conftest import ORDER_PERMS
from tests.integration.nutrition_order.support import (
    API,
    BASE,
    create_encounter,
    create_order,
    create_patient,
    create_practitioner,
    encounter_body,
    full_body,
    observation_body,
    order_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=ORDER_PERMS):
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
    return await create_order(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=order_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "NutritionOrder"
    assert int(resp.json()["id"]) >= 790000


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
    await create_order(client, order_body(status=status))
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize("element", ["status", "intent", "patient", "dateTime"])
async def test_required_elements(client, element):
    body = order_body()
    del body[element]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"patient": "Patient/1"},
        {"identifier": "NO-1"},
        {"supplement": {"productName": "x"}},
        {"oralDiet": "soft"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=order_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=order_body(stauts="active"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"patient": {"reference": "Patient/999999"}},
        {"encounter": {"reference": "Encounter/999999"}},
        {"orderer": {"reference": "Practitioner/999999"}},
        {"allergyIntolerance": [{"reference": "AllergyIntolerance/999999"}]},
        {"note": [{"text": "x", "authorReference": {"reference": "Patient/999999"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=order_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_canonical_references_are_stored_as_sent(client):
    extra = {
        "orderer": {"identifier": {"system": "urn:p", "value": "P-1"}},
        "instantiatesCanonical": [
            "https://fhir-server.dev/fhir/ActivityDefinition/missing"
        ],
    }
    record = await create_order(client, order_body(**extra))
    data = (await client.get(f"{BASE}/{record}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_an_order_is_checked(client):
    record = await create_order(client, order_body())
    ok = observation_body(basedOn=[{"reference": f"NutritionOrder/{record}"}])
    assert (await client.post(f"{API}/observations/", json=ok)).status_code == 201
    missing = observation_body(basedOn=[{"reference": "NutritionOrder/999999"}])
    resp = await client.post(f"{API}/observations/", json=missing)
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    record = await create_order(client, order_body())
    xml = await client.get(
        f"{BASE}/{record}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    record, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{record}",
        json={
            "status": "completed",
            "oralDiet": {
                "type": [{"coding": [{"system": "urn:diet", "code": "soft"}]}]
            },
            "supplement": None,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["enteralFormula"]  # untouched
    assert await _total(client, status="completed") == 1
    assert await _total(client, oraldiet="soft") == 1
    assert await _total(client, oraldiet="low-sodium") == 0
    assert await _total(client, **{"supplement:missing": "true"}) == 1


async def test_patch_null_clears(client):
    record, _ = await _full(client)
    elements = (
        "identifier",
        "instantiatesCanonical",
        "instantiatesUri",
        "encounter",
        "orderer",
        "oralDiet",
        "supplement",
        "enteralFormula",
    )
    resp = await client.patch(f"{BASE}/{record}", json=dict.fromkeys(elements))
    assert resp.status_code == 200, resp.text
    assert not set(elements) & set(resp.json())
    for name in (
        "identifier",
        "instantiates-canonical",
        "instantiates-uri",
        "encounter",
        "provider",
        "oraldiet",
        "supplement",
        "formula",
        "additive",
    ):
        found = await _total(client, _id=str(record), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    record = await create_order(client, order_body())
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
    record = await create_order(client, order_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{record}")).status_code == 404
    patched = await client.patch(f"{BASE}/{record}", json={"status": "completed"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{record}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["nutrition_order:read"])
    resp = await client.post(BASE + "/", json=order_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": ORDER_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=order_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/790000")).status_code == 403
