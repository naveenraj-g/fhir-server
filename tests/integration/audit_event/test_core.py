"""Core AuditEvent endpoint coverage.

AuditEvent is stored content-based: the request body (genuine FHIR R4 AuditEvent JSON) is
validated and stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search
parameters are indexed (https://www.hl7.org/fhir/R4/auditevent.html#search).

Create, read, the absence of patch and delete (audit records are append-only), auth and the
existence checks on local references; search lives in test_search.py. R4 requires `type`,
`recorded`, `agent.requestor` and `source.observer`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.audit_event.conftest import AUDIT_PERMS
from tests.integration.audit_event.support import (
    BASE,
    ELSEWHERE,
    audit_event_body,
    create_audit_event,
    create_organization,
    create_patient,
    create_practitioner,
    full_body,
)


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=AUDIT_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    patient = await create_patient(client)
    practitioner = await create_practitioner(client)
    organization = await create_organization(client)
    body = full_body(patient, practitioner, organization)
    return await create_audit_event(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=audit_event_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "AuditEvent"
    assert int(resp.json()["id"]) >= 340000


async def test_create_full_round_trip(client):
    event, body = await _full(client)
    data = (await client.get(f"{BASE}/{event}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize(
    "extra",
    [{"action": a} for a in ("C", "R", "U", "D", "E")]
    + [{"outcome": o} for o in ("0", "4", "8", "12")],
)
async def test_every_code_round_trips(client, extra):
    event = await create_audit_event(client, audit_event_body(**extra))
    data = (await client.get(f"{BASE}/{event}")).json()
    assert {k: data[k] for k in extra} == extra
    assert await _total(client, **extra) == 1


@pytest.mark.parametrize("missing", ["type", "agent", "source"])
async def test_required_elements(client, missing):
    body = audit_event_body()
    del body[missing]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"action": "X"},
        {"outcome": "1"},
        {"agent": [{}]},
        {"source": {"site": "x"}},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=audit_event_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=audit_event_body(actoin="R"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"agent": [{"requestor": True, "who": {"reference": "Practitioner/999999"}}]},
        {"agent": [{"requestor": True, "location": {"reference": "Location/999999"}}]},
        {"source": {"observer": {"reference": "Organization/999999"}}},
        {"entity": [{"what": {"reference": "Observation/999999"}}]},
        {"entity": [{"what": {"reference": "AuditEvent/999999"}}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=audit_event_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_absolute_logical_and_unbuilt_references_are_stored_as_sent(client):
    entity = [
        {"what": {"reference": f"{ELSEWHERE}/Observation/1"}},
        {"what": {"identifier": {"system": "urn:e", "value": "E-1"}}},
        {"what": {"reference": "CatalogEntry/999999"}},
    ]
    event = await create_audit_event(client, audit_event_body(entity=entity))
    assert (await client.get(f"{BASE}/{event}")).json()["entity"] == entity


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    event = await create_audit_event(client, audit_event_body())
    xml = await client.get(
        f"{BASE}/{event}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Append-only ----------------------------------------------------------------------------


@pytest.mark.parametrize("method", ["patch", "put", "delete"])
async def test_an_audit_event_cannot_be_changed_or_removed(client, method):
    event = await create_audit_event(client, audit_event_body(action="R"))
    kwargs = {} if method == "delete" else {"json": {"action": "D"}}
    resp = await getattr(client, method)(f"{BASE}/{event}", **kwargs)
    assert resp.status_code == 405, resp.text
    assert (await client.get(f"{BASE}/{event}")).json()["action"] == "R"


async def test_metadata_lists_no_patch_or_delete(client):
    statement = (await client.get("/api/fhir/v1/metadata")).json()
    entries = [r for r in statement["rest"][0]["resource"] if r["type"] == "AuditEvent"]
    for entry in entries:  # only when the route is enabled
        assert {i["code"] for i in entry["interaction"]} == {
            "read",
            "create",
            "search-type",
        }


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    event = await create_audit_event(client, audit_event_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{event}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["audit_event:read"])
    resp = await client.post(BASE + "/", json=audit_event_body())
    assert resp.status_code == 403
    _as_user(permissions=["audit_event:create"])
    assert (await client.get(BASE + "/")).status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": AUDIT_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=audit_event_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/340000")).status_code == 403
