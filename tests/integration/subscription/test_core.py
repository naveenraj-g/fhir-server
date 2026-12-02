"""Core Subscription endpoint coverage.

Subscription is stored content-based: the request body (genuine FHIR R4 JSON) is validated and
stored whole in `content`, every response is FHIR R4, and only the FHIR R4 search parameters are
indexed (https://www.hl7.org/fhir/R4/subscription.html#search).

Create, read, patch, delete and auth; search lives in test_search.py. A Subscription references
no other resource, so there are no reference checks of its own. R4 requires `status`, `reason`,
`criteria` and `channel` (with its `type`).
"""

import pytest
from fastapi import Request

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.assertions import assert_operation_outcome
from tests.integration.subscription.conftest import SUBSCRIPTION_PERMS
from tests.integration.subscription.support import (
    API,
    BASE,
    create_patient,
    create_subscription,
    full_body,
    subscription_body,
)

STATUSES = ("requested", "active", "error", "off")
CHANNELS = ("rest-hook", "websocket", "email", "sms", "message")


@pytest.fixture
def native_validation(monkeypatch):
    """The base R4 validator may be switched off in configs/config.yaml. Tests that assert "a
    key that isn't FHIR is a 422" need it on: the project's own structural check."""
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def _as_user(sub="u-test", org_id="org-test", permissions=SUBSCRIPTION_PERMS):
    app.dependency_overrides[get_current_user] = make_test_user(
        sub=sub, org_id=org_id, permissions=permissions
    )


async def _total(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).json()["total"]


# -- Create / read --------------------------------------------------------------------------


async def test_create_minimal(client):
    resp = await client.post(BASE + "/", json=subscription_body())
    assert resp.status_code == 201, resp.text
    assert "application/fhir+json" in resp.headers["content-type"]
    assert resp.json()["resourceType"] == "Subscription"
    assert int(resp.json()["id"]) >= 910000


async def test_create_full_round_trip(client):
    body = full_body()
    subscription = await create_subscription(client, body)
    data = (await client.get(f"{BASE}/{subscription}")).json()
    expected = {k: v for k, v in body.items() if k != "resourceType"}
    assert {
        k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")
    } == expected


@pytest.mark.parametrize("status", STATUSES)
async def test_every_status_round_trips(client, status):
    subscription = await create_subscription(client, subscription_body(status=status))
    assert (await client.get(f"{BASE}/{subscription}")).json()["status"] == status
    assert await _total(client, status=status) == 1


@pytest.mark.parametrize("channel", CHANNELS)
async def test_every_channel_type_round_trips(client, channel):
    await create_subscription(client, subscription_body(channel={"type": channel}))
    assert await _total(client, type=channel) == 1


@pytest.mark.parametrize("element", ["status", "reason", "criteria", "channel"])
async def test_required_elements(client, element):
    body = subscription_body()
    del body[element]
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 422, resp.text


async def test_channel_type_is_required(client):
    resp = await client.post(
        BASE + "/", json=subscription_body(channel={"endpoint": "https://x.dev/h"})
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "paused"},
        {"channel": {"type": "carrier-pigeon"}},
        {"channel": [{"type": "rest-hook"}]},
        {"channel": {"type": "rest-hook", "header": "X: y"}},
        {"contact": {"system": "email", "value": "x"}},
        {"end": "tomorrow"},
    ],
)
async def test_bad_values_are_rejected(client, extra):
    resp = await client.post(BASE + "/", json=subscription_body(**extra))
    assert resp.status_code == 422, resp.text


async def test_non_fhir_key_is_rejected(client, native_validation):
    resp = await client.post(BASE + "/", json=subscription_body(topic="x"))
    assert resp.status_code == 422, resp.text


async def test_a_reference_to_a_subscription_is_checked(client):
    subscription = await create_subscription(client, subscription_body())
    patient = await create_patient(client)

    def condition(target: str) -> dict:
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{patient}"},
            "evidence": [{"detail": [{"reference": target}]}],
        }

    ok = await client.post(
        f"{API}/conditions/", json=condition(f"Subscription/{subscription}")
    )
    assert ok.status_code == 201, ok.text
    resp = await client.post(
        f"{API}/conditions/", json=condition("Subscription/999999")
    )
    assert resp.status_code == 422, resp.text


async def test_read_not_found_and_xml_not_acceptable(client):
    missing = await client.get(f"{BASE}/999999")
    assert_operation_outcome(missing.json(), 404, missing.status_code)
    subscription = await create_subscription(client, subscription_body())
    xml = await client.get(
        f"{BASE}/{subscription}", headers={"Accept": "application/fhir+xml"}
    )
    assert xml.status_code == 406


# -- Patch / delete -------------------------------------------------------------------------


async def test_patch_updates_document_and_index(client):
    subscription = await create_subscription(client, full_body())
    resp = await client.patch(
        f"{BASE}/{subscription}",
        json={
            "status": "off",
            "criteria": "Patient?active=true",
            "channel": {"type": "email", "endpoint": "mailto:ops@fhir-server.dev"},
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["reason"] == "Monitor observations"  # untouched
    assert await _total(client, status="off") == 1
    assert await _total(client, status="active") == 0
    assert await _total(client, type="email") == 1
    assert await _total(client, type="rest-hook") == 0
    assert await _total(client, criteria="patient") == 1
    assert await _total(client, url="https://fhir-server.dev/hooks/observations") == 0
    assert await _total(client, payload="application/fhir+json") == 0


async def test_patch_null_clears(client):
    subscription = await create_subscription(client, full_body())
    resp = await client.patch(
        f"{BASE}/{subscription}", json={"contact": None, "end": None}
    )
    assert resp.status_code == 200, resp.text
    assert not {"contact", "end"} & set(resp.json())
    assert await _total(client, **{"contact:missing": "true"}) == 1


async def test_patch_with_a_bad_value_writes_nothing(client):
    subscription = await create_subscription(client, subscription_body())
    resp = await client.patch(f"{BASE}/{subscription}", json={"status": "paused"})
    assert resp.status_code == 422, resp.text
    assert (await client.get(f"{BASE}/{subscription}")).json()["status"] == "requested"


async def test_patch_not_found(client):
    resp = await client.patch(f"{BASE}/999999", json={"status": "off"})
    assert resp.status_code == 404


async def test_delete(client):
    subscription = await create_subscription(client, full_body())
    assert (await client.delete(f"{BASE}/{subscription}")).status_code == 204
    assert (await client.get(f"{BASE}/{subscription}")).status_code == 404
    assert await _total(client) == 0


# -- Auth -----------------------------------------------------------------------------------


async def test_cross_org_is_404_and_search_is_isolated(client):
    subscription = await create_subscription(client, subscription_body())
    _as_user(org_id="org-other")
    assert (await client.get(f"{BASE}/{subscription}")).status_code == 404
    patched = await client.patch(f"{BASE}/{subscription}", json={"status": "off"})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{subscription}")).status_code == 404
    assert await _total(client) == 0


async def test_missing_scope_is_403(client):
    _as_user(permissions=["subscription:read"])
    resp = await client.post(BASE + "/", json=subscription_body())
    assert resp.status_code == 403


async def test_org_less_token_is_403(client):
    async def _no_org(request: Request):
        request.state.user = {"sub": "u", "permissions": SUBSCRIPTION_PERMS}

    app.dependency_overrides[get_current_user] = _no_org
    assert (await client.post(BASE + "/", json=subscription_body())).status_code == 403
    assert (await client.get(BASE + "/")).status_code == 403
    assert (await client.get(f"{BASE}/910000")).status_code == 403
