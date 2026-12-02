"""FHIR R4 search over MessageHeader (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/messageheader.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.message_header.support import (
    API,
    BASE,
    EVENTS,
    create_header,
    create_targets,
    header_body,
)

ALL = {"a", "b", "c"}
RESPONSE = "http://hl7.org/fhir/response-code"


@pytest.fixture
async def world(client):
    """a  an admin-notify message from the organization (also responsible), entered and
          authored by the practitioner, from "Hospital system", to a lab receiver (the
          organization, device target) and an archive, answering msg-0001 ok, about the patient
    b  a diagnosticreport-provide message from the practitioner, with a uri event and a
          transient-error response
    c  a bare message
    """
    w = await create_targets(client)
    org = {"reference": f"Organization/{w['organization']}"}
    prac = {"reference": f"Practitioner/{w['practitioner']}"}
    w["a"] = await create_header(
        client,
        header_body(
            destination=[
                {
                    "name": "Lab receiver",
                    "endpoint": "https://fhir-server.dev/receive",
                    "target": {"reference": f"Device/{w['device']}"},
                    "receiver": org,
                },
                {"name": "Archive", "endpoint": "https://fhir-server.dev/archive"},
            ],
            sender=org,
            responsible=org,
            enterer=prac,
            author=prac,
            source={
                "name": "Hospital system",
                "endpoint": "https://fhir-server.dev/send",
            },
            response={"identifier": "msg-0001", "code": "ok"},
            focus=[{"reference": f"Patient/{w['patient']}"}],
        ),
    )
    b = header_body(
        sender=prac,
        source={"name": "Clinic", "endpoint": "https://fhir-server.dev/clinic"},
        response={"identifier": "msg-0002", "code": "transient-error"},
    )
    del b["eventCoding"]
    b["eventUri"] = "https://fhir-server.dev/fhir/MessageDefinition/custom"
    w["b"] = await create_header(client, b)
    c = header_body(eventCoding={"system": EVENTS, "code": "patient-link"})
    c["source"] = {"endpoint": "https://fhir-server.dev/bare"}
    w["c"] = await create_header(client, c)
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


def _of_type(bundle: dict, rtype: str, mode: str) -> set[int]:
    return {
        int(e["resource"]["id"])
        for e in bundle.get("entry") or []
        if e["resource"]["resourceType"] == rtype and e["search"]["mode"] == mode
    }


async def _status_code(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).status_code


@pytest.mark.parametrize(
    ("param", "value", "expected"),
    [
        ("event", "admin-notify", {"a"}),
        ("event", f"{EVENTS}|admin-notify", {"a"}),
        ("event", "urn:other|admin-notify", set()),
        ("event", "https://fhir-server.dev/fhir/MessageDefinition/custom", {"b"}),
        ("event", "|https://fhir-server.dev/fhir/MessageDefinition/custom", {"b"}),
        ("event:not", "admin-notify", {"b", "c"}),
        ("code", "ok", {"a"}),
        ("code", f"{RESPONSE}|transient-error", {"b"}),
        ("code", "urn:other|ok", set()),
        ("code", "nonsense", set()),
        ("code:missing", "true", {"c"}),
        ("response-id", "msg-0001", {"a"}),
        ("response-id", "urn:x|msg-0001", set()),
        ("response-id:missing", "true", {"c"}),
        ("source", "hospital", {"a"}),
        ("source", "system", set()),  # starts-with
        ("source:contains", "system", {"a"}),
        ("source:exact", "Clinic", {"b"}),
        ("source:missing", "true", {"c"}),
        ("source-uri", "https://fhir-server.dev/send", {"a"}),
        ("source-uri:below", "https://fhir-server.dev", ALL),
        ("source-uri:above", "https://fhir-server.dev/clinic/v2", {"b"}),
        ("destination", "lab", {"a"}),
        ("destination", "archive", {"a"}),
        ("destination:missing", "true", {"b", "c"}),
        ("destination-uri", "https://fhir-server.dev/archive", {"a"}),
        ("destination-uri:below", "https://fhir-server.dev", {"a"}),
        ("destination-uri:missing", "true", {"b", "c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


@pytest.mark.parametrize(
    ("param", "rtype", "target", "expected"),
    [
        ("sender", "Organization", "organization", {"a"}),
        ("sender", "Practitioner", "practitioner", {"b"}),
        ("responsible", "Organization", "organization", {"a"}),
        ("enterer", "Practitioner", "practitioner", {"a"}),
        ("author", "Practitioner", "practitioner", {"a"}),
        ("receiver", "Organization", "organization", {"a"}),
        ("target", "Device", "device", {"a"}),
        ("focus", "Patient", "patient", {"a"}),
    ],
)
async def test_references(client, world, param, rtype, target, expected):
    value = f"{rtype}/{world[target]}"
    assert await _keys(client, world, **{param: value}) == expected
    assert (
        await _keys(client, world, **{f"{param}:{rtype}": str(world[target])})
        == expected
    )
    chained = {f"{param}:{rtype}._id": str(world[target])}
    assert await _keys(client, world, **chained) == expected


async def test_multi_target_references_reject_a_bare_id(client, world):
    for param in ("sender", "responsible", "enterer", "author", "receiver", "focus"):
        value = str(world["organization"])
        assert await _status_code(client, **{param: value}) == 400, param
    # one target type: a bare id is fine
    assert await _keys(client, world, target=str(world["device"])) == {"a"}


async def test_missing_reference(client, world):
    assert await _keys(client, world, **{"sender:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"receiver:missing": "true"}) == {"b", "c"}
    assert await _keys(client, world, **{"focus:missing": "true"}) == {"b", "c"}
    assert await _keys(client, world, **{"enterer:missing": "false"}) == {"a"}


async def test_a_type_is_part_of_the_reference_match(client, world):
    wrong = f"Practitioner/{world['organization']}"
    assert await _keys(client, world, sender=wrong) == set()


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("sender", "Organization", "organization"),
        ("responsible", "Organization", "organization"),
        ("enterer", "Practitioner", "practitioner"),
        ("author", "Practitioner", "practitioner"),
        ("receiver", "Organization", "organization"),
        ("target", "Device", "device"),
        ("focus", "Patient", "patient"),
    ],
)
async def test_include(client, world, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"MessageHeader:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("organizations", "organization", "sender", {"a"}),
        ("organizations", "organization", "responsible", {"a"}),
        ("organizations", "organization", "receiver", {"a"}),
        ("practitioners", "practitioner", "sender", {"b"}),
        ("practitioners", "practitioner", "author", {"a"}),
        ("practitioners", "practitioner", "enterer", {"a"}),
        ("devices", "device", "target", {"a"}),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"MessageHeader:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "MessageHeader", "include") == {
        world[k] for k in expected
    }


async def test_entry_full_url_uses_the_route(client, world):
    bundle = await _search(client, {"_id": str(world["a"])})
    assert bundle["entry"][0]["fullUrl"].endswith(f"/message-headers/{world['a']}")


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"MessageHeader/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Practitioner/{world['practitioner']}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


async def test_sort_count_and_handling(client, world):
    for name in (
        "author",
        "code",
        "destination",
        "destination-uri",
        "enterer",
        "event",
        "focus",
        "receiver",
        "response-id",
        "responsible",
        "sender",
        "source",
        "source-uri",
        "target",
    ):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"code:exact": "ok"}) == 400
    post = await client.post(BASE + "/_search", data={"response-id": "msg-0001"})
    assert post.json()["total"] == 1
