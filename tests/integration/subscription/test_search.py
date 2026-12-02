"""FHIR R4 search over Subscription (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/subscription.html#search).

One block per search parameter, then result parameters and handling. A Subscription references
no other resource, so there is no chaining, `_include` or `_revinclude` to test (apart from
`Provenance:target`).
"""

import pytest

from tests.integration.subscription.support import (
    API,
    BASE,
    ENDPOINT,
    create_practitioner,
    create_subscription,
    subscription_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/subscription-status"
CHANNEL = "http://hl7.org/fhir/subscription-channel-type"


@pytest.fixture
async def world(client):
    """a  active rest-hook subscription for glucose observations to /hooks/observations, JSON
          payload, contacts ops@ (email, work) and a phone
    b  an off email subscription for patients, no endpoint payload, one contact
    c  a requested sms subscription with no contact
    """
    w = {}
    w["a"] = await create_subscription(
        client,
        subscription_body(
            status="active",
            criteria="Observation?code=http://loinc.org|2339-0",
            contact=[
                {"system": "email", "value": "ops@fhir-server.dev", "use": "work"},
                {"system": "phone", "value": "555-9988"},
            ],
            channel={
                "type": "rest-hook",
                "endpoint": f"{ENDPOINT}/observations",
                "payload": "application/fhir+json",
            },
        ),
    )
    w["b"] = await create_subscription(
        client,
        subscription_body(
            status="off",
            criteria="Patient?active=true",
            contact=[{"system": "email", "value": "desk@fhir-server.dev"}],
            channel={"type": "email", "endpoint": "mailto:desk@fhir-server.dev"},
        ),
    )
    w["c"] = await create_subscription(
        client,
        subscription_body(
            criteria="Encounter?status=in-progress", channel={"type": "sms"}
        ),
    )
    return w


async def _search(client, params) -> dict:
    resp = await client.get(BASE + "/", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _keys(client, world, **params) -> set[str]:
    bundle = await _search(client, {**params, "_count": "50"})
    ids = {
        int(e["resource"]["id"])
        for e in bundle.get("entry") or []
        if e["search"]["mode"] == "match"
    }
    return {k for k in ALL if world[k] in ids}


async def _status_code(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).status_code


@pytest.mark.parametrize(
    ("param", "value", "expected"),
    [
        ("status", "active", {"a"}),
        ("status", f"{STATUS}|off", {"b"}),
        ("status", "urn:other|active", set()),
        ("status", "nonsense", set()),
        ("status", "off,requested", {"b", "c"}),
        ("status:not", "active", {"b", "c"}),
        ("type", "rest-hook", {"a"}),
        ("type", f"{CHANNEL}|email", {"b"}),
        ("type", "|sms", set()),
        ("type:not", "email", {"a", "c"}),
        ("criteria", "observation", {"a"}),
        ("criteria", "?code", set()),  # starts-with, not contains
        ("criteria:contains", "status=in", {"c"}),
        ("criteria:exact", "Patient?active=true", {"b"}),
        ("payload", "application/fhir+json", {"a"}),
        ("payload", "urn:x|application/fhir+json", set()),
        ("payload:missing", "true", {"b", "c"}),
        ("url", f"{ENDPOINT}/observations", {"a"}),
        ("url", ENDPOINT, set()),
        ("url:below", ENDPOINT, {"a"}),
        ("url:above", f"{ENDPOINT}/observations/v2", {"a"}),
        ("url:missing", "true", {"c"}),
        ("contact", "ops@fhir-server.dev", {"a"}),
        ("contact", "work|ops@fhir-server.dev", {"a"}),
        ("contact", "home|ops@fhir-server.dev", set()),
        ("contact", "555-9988", {"a"}),
        ("contact:missing", "true", {"c"}),
        ("contact:not", "ops@fhir-server.dev", {"b", "c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


async def test_entry_full_url_uses_the_route(client, world):
    bundle = await _search(client, {"_id": str(world["a"])})
    assert bundle["entry"][0]["fullUrl"].endswith(f"/subscriptions/{world['a']}")


async def test_revinclude_provenance(client, world):
    practitioner = await create_practitioner(client)
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Subscription/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Practitioner/{practitioner}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    included = {
        int(e["resource"]["id"])
        for e in bundle["entry"]
        if e["resource"]["resourceType"] == "Provenance"
        and e["search"]["mode"] == "include"
    }
    assert included == {int(provenance.json()["id"])}


async def test_sort_count_and_handling(client, world):
    for name in ("contact", "criteria", "payload", "status", "type", "url"):
        assert await _status_code(client, _sort=name) == 200, name
    bundle = await _search(client, {"_sort": "criteria"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [
        world["c"],
        world["a"],
        world["b"],
    ]  # encounter, observation, patient
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "active"}) == 400
    assert await _status_code(client, **{"type:above": "rest-hook"}) == 400
    post = await client.post(BASE + "/_search", data={"status": "active"})
    assert post.json()["total"] == 1
