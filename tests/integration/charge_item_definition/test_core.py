"""Core ChargeItemDefinition endpoint coverage.

ChargeItemDefinition is the one resource this server serves in FHIR R5 (the rest are R4): the
request body (genuine FHIR R5 JSON) is validated against R5 and stored whole in `content`, every
response is FHIR R5, and only the R5 search parameters (plus `instance`) are indexed
(https://hl7.org/fhir/R5/chargeitemdefinition.html#search).

Create, read, patch, delete, auth, the R5 shape and the checks on `instance`; search lives in
test_search.py. R5 requires only `status`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.charge_item_definition.conftest import DEFINITION_PERMS
from tests.integration.charge_item_definition.support import (
    API,
    BASE,
    INSTANCE_ROUTES,
    create_definition,
    create_instance,
    create_medication,
    create_organization,
    definition_body,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=DEFINITION_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    body = full_body(
        {
            "organization": await create_organization(client),
            "medication": await create_medication(client),
        }
    )
    return await create_definition(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=definition_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "ChargeItemDefinition"
    assert int(resp.json()["id"]) >= 710000


async def test_create_full_round_trip(client):
    definition, body = await _full(client)
    data = (await client.get(f"{BASE}/{definition}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", ["draft", "active", "retired", "unknown"])
async def test_every_status_round_trips(client, status):
    definition = await create_definition(client, definition_body(status=status))
    assert (await client.get(f"{BASE}/{definition}")).json()["status"] == status
    assert await _total(client, status=status) == 1


async def test_status_is_the_only_required_element(client, native_validation):
    body = definition_body()
    del body["status"]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text
    # R4 also required `url`; R5 does not
    created = await client.post(BASE + "/", json={"status": "draft"})
    assert created.status_code == 201, created.text


async def test_served_as_r5(client):
    """The resource says which release it follows, in `meta.profile`; R4 resources do not."""
    definition = await create_definition(client, definition_body())
    meta = (await client.get(f"{BASE}/{definition}")).json()["meta"]
    assert meta["profile"] == [
        "http://hl7.org/fhir/StructureDefinition/ChargeItemDefinition|5.0.0"
    ]
    organization = await create_organization(client)
    other = (await client.get(f"{API}/organizations/{organization}")).json()
    assert "profile" not in other["meta"]


# -- The R5 shape ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "extra"),
    [
        (
            "top-level effectivePeriod (R4)",
            {"effectivePeriod": {"start": "2026-01-01"}},
        ),
        (
            "applicability description/language/expression (R4)",
            {"applicability": [{"description": "d", "expression": "true"}]},
        ),
        ("topic (a stale R5 schema element)", {"topic": [{"text": "x"}]}),
        ("a misspelled element", {"titel": "x"}),
    ],
)
async def test_r4_shape_is_rejected(client, native_validation, label, extra):
    resp = await client.post(BASE + "/", json=definition_body(**extra))
    assert resp.status_code == 422, (label, resp.text)


async def test_r5_elements_round_trip(client, native_validation):
    extra = {
        "name": "ConsultationTariff",
        "versionAlgorithmCoding": {"system": "urn:va", "code": "semver"},
        "copyrightLabel": "Example hospital",
        "applicability": [
            {
                "condition": {
                    "language": "text/cql-identifier",  # an R5 Expression language
                    "expression": "Over18",
                },
                "relatedArtifact": {"type": "justification", "display": "Policy 4"},
            },
            {"effectivePeriod": {"start": "2026-07-01"}},
        ],
        "propertyGroup": [
            {
                "applicability": [{"condition": {"expression": "true"}}],
                "priceComponent": [
                    {"type": "discount", "factor": 0.1},
                    {"type": "tax", "amount": {"value": 5, "currency": "INR"}},
                ],
            }
        ],
    }
    definition = await create_definition(client, definition_body(**extra))
    data = (await client.get(f"{BASE}/{definition}")).json()
    assert {k: data[k] for k in extra} == extra


@pytest.mark.parametrize(
    ("label", "extra"),
    [
        (
            "price without type",
            {"propertyGroup": [{"priceComponent": [{"factor": 1}]}]},
        ),
        (
            "price with an unknown type",
            {"propertyGroup": [{"priceComponent": [{"type": "free"}]}]},
        ),
        (
            "related artifact without type",
            {"applicability": [{"relatedArtifact": {"display": "x"}}]},
        ),
        (
            "related artifact with an unknown type",
            {"applicability": [{"relatedArtifact": {"type": "mentions"}}]},
        ),
    ],
)
async def test_price_component_and_related_artifact_rules(
    client, native_validation, label, extra
):
    resp = await client.post(BASE + "/", json=definition_body(**extra))
    assert resp.status_code == 422, (label, resp.text)


# -- instance -------------------------------------------------------------------------------


@pytest.mark.parametrize("resource_type", sorted(INSTANCE_ROUTES))
async def test_every_instance_type_is_accepted_and_checked(client, resource_type):
    """The seven R5 targets: a real row is accepted, a missing one is a 422."""
    row = await create_instance(client, resource_type)
    definition = await create_definition(
        client,
        definition_body(instance=[{"reference": f"{resource_type}/{row}"}]),
    )
    data = (await client.get(f"{BASE}/{definition}")).json()
    assert data["instance"] == [{"reference": f"{resource_type}/{row}"}]
    missing = await client.post(
        BASE + "/",
        json=definition_body(instance=[{"reference": f"{resource_type}/999999"}]),
    )
    assert missing.status_code == 422, missing.text
    assert "does not exist" in missing.text


async def test_device_definition_is_a_valid_target_stored_as_sent(client):
    """This server has no DeviceDefinition resource, so nothing can be checked."""
    body = definition_body(instance=[{"reference": "DeviceDefinition/5"}])
    definition = await create_definition(client, body)
    data = (await client.get(f"{BASE}/{definition}")).json()
    assert data["instance"] == [{"reference": "DeviceDefinition/5"}]


@pytest.mark.parametrize(
    "instance",
    [
        {"reference": "Patient/1"},
        {"reference": "Organization/190001"},
        {"type": "Patient", "identifier": {"system": "urn:i", "value": "P-1"}},
        {"reference": "Medication/250001", "type": "Patient"},
    ],
)
async def test_other_resource_types_are_not_instance_targets(client, instance):
    resp = await client.post(BASE + "/", json=definition_body(instance=[instance]))
    assert resp.status_code == 422, resp.text
    assert "is not a valid target" in resp.text


async def test_patch_checks_instance_targets_too(client):
    definition = await create_definition(client, definition_body())
    resp = await client.patch(
        f"{BASE}/{definition}", json={"instance": [{"reference": "Patient/1"}]}
    )
    assert resp.status_code == 422, resp.text
    assert "instance" not in (await client.get(f"{BASE}/{definition}")).json()


async def test_bad_status_is_rejected(client):
    resp = await client.post(BASE + "/", json=definition_body(status="live"))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=definition_body(titel="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"instance": [{"reference": "Medication/999999"}]},
        {"identifier": [{"assigner": {"reference": "Organization/999999"}}]},
        {
            "useContext": [
                {"code": {}, "valueReference": {"reference": "Organization/999999"}}
            ]
        },
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=definition_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_canonicals_and_external_references_are_stored_as_sent(client):
    extra = {
        "partOf": [
            "ChargeItemDefinition/999999"
        ],  # a canonical string, not a Reference
        "instance": [
            {"reference": "https://other.example.org/fhir/Device/1"},
            {"identifier": {"system": "urn:i", "value": "I-1"}},
        ],
    }
    definition = await create_definition(client, definition_body(**extra))
    data = (await client.get(f"{BASE}/{definition}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    definition = await create_definition(client, definition_body())
    xml = await client.get(
        f"{BASE}/{definition}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    definition, _ = await _full(client)
    resp = await client.patch(f"{BASE}/{definition}", json={"status": "retired"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "Consultation tariff"  # untouched
    assert await _total(client, status="retired") == 1
    assert await _total(client, status="active") == 0


async def test_patch_replaces_lists_and_null_clears(client):
    definition, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{definition}",
        json={
            "useContext": [],
            "jurisdiction": [],
            "identifier": [],
            "title": None,
            "applicability": [],
        },
    )
    assert resp.status_code == 200, resp.text
    assert not {"useContext", "identifier", "title"} & set(resp.json())
    for name in (
        "context",
        "context-type",
        "jurisdiction",
        "identifier",
        "title",
        "effective",
    ):
        assert await _total(client, **{f"{name}:missing": "true"}) == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    definition = await create_definition(client, definition_body())
    resp = await client.patch(
        f"{BASE}/{definition}",
        json={"instance": [{"reference": "Medication/999999"}]},
    )
    assert resp.status_code == 422, resp.text
    assert "instance" not in (await client.get(f"{BASE}/{definition}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "active"})
    assert resp.status_code == 404


async def test_delete(client):
    definition, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{definition}")).status_code == 204
    assert (await client.get(f"{BASE}/{definition}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    definition = await create_definition(client, definition_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{definition}")).status_code == 404
    patched = await client.patch(f"{BASE}/{definition}", json={"status": "draft"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{definition}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["charge_item_definition:read"])
    resp = await client.post(BASE + "/", json=definition_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": DEFINITION_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=definition_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/710000")).status_code == 403
