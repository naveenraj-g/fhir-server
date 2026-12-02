"""Core MessageHeader endpoint coverage.

MessageHeader is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/messageheader.html#search).

Create, read, patch, delete, auth and the existence checks on local references; search lives in
test_search.py. R4 requires `event[x]` and `source.endpoint`.
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.message_header.conftest import HEADER_PERMS
from tests.integration.message_header.support import (
    API,
    BASE,
    create_header,
    create_patient,
    create_targets,
    full_body,
    header_body,
)

CODES = ("ok", "transient-error", "fatal-error")


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=HEADER_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _full(client) -> tuple[int, dict]:
    body = full_body(await create_targets(client))
    return await create_header(client, body), body


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=header_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "MessageHeader"
    assert int(resp.json()["id"]) >= 920000


async def test_create_full_round_trip(client):
    header, body = await _full(client)
    data = (await client.get(f"{BASE}/{header}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


async def test_event_can_be_a_uri(client):
    body = header_body()
    del body["eventCoding"]
    body["eventUri"] = "https://fhir-server.dev/fhir/MessageDefinition/custom-event"
    header = await create_header(client, body)
    data = (await client.get(f"{BASE}/{header}")).json()
    assert data["eventUri"] == body["eventUri"]
    assert await _total(client, event=body["eventUri"]) == 1


@pytest.mark.parametrize("code", CODES)
async def test_every_response_code_round_trips(client, code):
    response = {"identifier": "msg-1", "code": code}
    await create_header(client, header_body(response=response))
    assert await _total(client, code=code) == 1


async def test_a_missing_event_is_not_caught_by_the_native_validator(client):
    """R4 requires `event[x]`, but neither the request schema (a choice element) nor the native
    validator can see it missing: only the `java_validator` backend rejects it. It is stored and
    simply has no `event` index value."""
    body = header_body()
    del body["eventCoding"]
    header = await create_header(client, body)
    assert await _total(client, _id=str(header), **{"event:missing": "true"}) == 1


@pytest.mark.parametrize(
    "extra",
    [
        {"source": {"name": "no endpoint"}},
        {"destination": [{"name": "no endpoint"}]},
        {"response": {"code": "ok"}},
        {"response": {"identifier": "m-1", "code": "maybe"}},
        {"sender": "Organization/1"},
        {"focus": {"reference": "Patient/1"}},
        {"eventCoding": "admin-notify"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=header_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_source_is_required(client):
    body = header_body()
    del body["source"]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=header_body(topic="x"))
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"sender": {"reference": "Organization/999999"}},
        {"responsible": {"reference": "Practitioner/999999"}},
        {"enterer": {"reference": "PractitionerRole/999999"}},
        {"author": {"reference": "Practitioner/999999"}},
        {
            "destination": [
                {
                    "endpoint": "https://x.dev/r",
                    "receiver": {"reference": "Organization/999999"},
                }
            ]
        },
        {
            "destination": [
                {
                    "endpoint": "https://x.dev/r",
                    "target": {"reference": "Device/999999"},
                }
            ]
        },
        {"focus": [{"reference": "Patient/999999"}]},
    ],
)
async def test_dangling_local_reference_is_rejected(client, extra):
    resp = await client.post(BASE + "/", json=header_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_logical_and_external_references_are_stored_as_sent(client):
    extra = {
        "sender": {"identifier": {"system": "urn:o", "value": "O-1"}},
        "focus": [{"reference": "https://other.fhir-server.dev/fhir/Patient/1"}],
        "definition": "MessageDefinition/999999",  # a canonical string, not a Reference
    }
    header = await create_header(client, header_body(**extra))
    data = (await client.get(f"{BASE}/{header}")).json()
    assert {k: data[k] for k in extra} == extra


async def test_a_reference_to_a_header_is_checked(client):
    header = await create_header(client, header_body())
    patient = await create_patient(client)

    def condition(target: str) -> dict:
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": target}]}],
        }

    ok = await client.post(
        f"{API}/conditions/", json=condition(f"MessageHeader/{header}")
    )
    assert ok.status_code == 201, ok.text
    resp = await client.post(
        f"{API}/conditions/", json=condition("MessageHeader/999999")
    )
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    header = await create_header(client, header_body())
    xml = await client.get(
        f"{BASE}/{header}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    header, _ = await _full(client)
    resp = await client.patch(
        f"{BASE}/{header}",
        json={
            "response": {"identifier": "msg-0002", "code": "fatal-error"},
            "destination": [
                {"name": "Other", "endpoint": "https://fhir-server.dev/other"}
            ],
            "focus": None,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["reason"] == {"text": "Result ready"}  # untouched
    assert await _total(client, code="fatal-error") == 1
    assert await _total(client, code="ok") == 0
    assert await _total(client, **{"response-id": "msg-0002"}) == 1
    assert await _total(client, destination="other") == 1
    assert await _total(client, destination="lab") == 0
    assert await _total(client, _id=str(header), **{"focus:missing": "true"}) == 1


async def test_patch_null_clears(client):
    header, _ = await _full(client)
    cleared = {
        "sender": "sender",
        "enterer": "enterer",
        "author": "author",
        "responsible": "responsible",
        "destination": "destination",
        "response": "code",
        "focus": "focus",
    }
    resp = await client.patch(
        f"{BASE}/{header}", json={element: None for element in cleared}
    )
    assert resp.status_code == 200, resp.text
    assert not set(cleared) & set(resp.json())
    for name in cleared.values():
        found = await _total(client, _id=str(header), **{f"{name}:missing": "true"})
        assert found == 1, name


async def test_patch_with_dangling_reference_writes_nothing(client):
    header = await create_header(client, header_body())
    resp = await client.patch(
        f"{BASE}/{header}", json={"sender": {"reference": "Organization/999999"}}
    )
    assert resp.status_code == 422, resp.text
    assert "sender" not in (await client.get(f"{BASE}/{header}")).json()


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"reason": {"text": "x"}})
    assert resp.status_code == 404


async def test_delete(client):
    header, _ = await _full(client)
    assert (await client.delete(f"{BASE}/{header}")).status_code == 204
    assert (await client.get(f"{BASE}/{header}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    header = await create_header(client, header_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{header}")).status_code == 404
    patched = await client.patch(f"{BASE}/{header}", json={"reason": {"text": "x"}})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{header}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["message_header:read"])
    resp = await client.post(BASE + "/", json=header_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": HEADER_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=header_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/920000")).status_code == 403
