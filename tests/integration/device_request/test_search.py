"""FHIR R4 search over DeviceRequest (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/devicerequest.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.device_request.support import (
    API,
    BASE,
    REQUEST_IDS,
    care_plan_body,
    concept,
    create_care_plan,
    create_device,
    create_encounter,
    create_observation,
    create_organization,
    create_patient,
    create_practitioner,
    create_request,
    encounter_body,
    observation_body,
    request_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/request-status"
INTENT = "http://hl7.org/fhir/request-intent"
PLAN = "https://fhir-server.dev/fhir/PlanDefinition/oxygen"
PROTOCOL = "https://fhir-server.dev/protocols/oxygen"


@pytest.fixture
async def world(client):
    """c  a bare proposal: intent, a concept code and a subject elsewhere
    a  active order for the patient in the encounter, coded "cpap", authored 2026-01-15, for
       2026-02, requester the practitioner, performer the organization, group RQ-1, a canonical
       and a uri
    b  completed plan for the device `dev` (codeReference), authored 2026-03-01, a Timing
       occurrence, based on and replacing `a`, performer the practitioner
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["enc"] = await create_encounter(client, encounter_body())
    w["pra"] = await create_practitioner(client)
    w["org"] = await create_organization(client)
    w["dev"] = await create_device(client)
    w["c"] = await create_request(client, request_body(intent="proposal"))
    w["a"] = await create_request(
        client,
        request_body(
            identifier=[{"system": REQUEST_IDS, "value": "DR-A"}],
            status="active",
            codeCodeableConcept=concept("urn:code", "cpap", "CPAP machine"),
            subject={"reference": f"Patient/{w['pat']}"},
            encounter={"reference": f"Encounter/{w['enc']}"},
            authoredOn="2026-01-15",
            occurrencePeriod={"start": "2026-02-01", "end": "2026-02-28"},
            requester={"reference": f"Practitioner/{w['pra']}"},
            performer={"reference": f"Organization/{w['org']}"},
            groupIdentifier={"system": "urn:requisition", "value": "RQ-1"},
            instantiatesCanonical=[f"{PLAN}|1.0"],
            instantiatesUri=[PROTOCOL],
            insurance=[{"identifier": {"system": "urn:i", "value": "I-1"}}],
        ),
    )
    previous = {"reference": f"DeviceRequest/{w['a']}"}
    w["b"] = await create_request(
        client,
        request_body(
            status="completed",
            intent="plan",
            codeReference={"reference": f"Device/{w['dev']}"},
            authoredOn="2026-03-01",
            occurrenceTiming={"event": ["2026-04-01"]},
            performer={"reference": f"Practitioner/{w['pra']}"},
            basedOn=[previous],
            priorRequest=[previous],
        ),
    )
    return w


async def _search(client, params) -> dict:
    resp = await client.get(BASE + "/", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _keys(client, world, **params) -> set[str]:
    bundle = await _search(client, params)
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


# -- tokens, dates and uris -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("param", "value", "expected"),
    [
        ("identifier", "DR-A", {"a"}),
        ("identifier", f"{REQUEST_IDS}|", {"a"}),
        ("status", "active", {"a"}),
        ("status", f"{STATUS}|completed", {"b"}),
        ("status", "urn:other|active", set()),
        ("status", "nonsense", set()),
        ("status:not", "active", {"b", "c"}),
        ("status:missing", "true", {"c"}),
        ("intent", "order", {"a"}),
        ("intent", f"{INTENT}|plan", {"b"}),
        ("intent:not", "order", {"b", "c"}),
        ("code", "urn:code|cpap", {"a"}),
        ("code:text", "cpap", {"a"}),
        ("group-identifier", "urn:requisition|RQ-1", {"a"}),
        ("group-identifier", "RQ-1", {"a"}),
        ("group-identifier:not", "RQ-1", {"b", "c"}),
        ("authored-on", "2026-01-15", {"a"}),
        ("authored-on", "ge2026-02-01", {"b"}),
        ("event-date", "2026-02", {"a"}),
        ("event-date", "2026-04", set()),  # a Timing is not part of R4's expression
        ("event-date:missing", "true", {"b", "c"}),
        ("instantiates-canonical", PLAN, {"a"}),
        ("instantiates-canonical", f"{PLAN}|1.0", {"a"}),
        ("instantiates-canonical", f"{PLAN}|2.0", set()),
        ("instantiates-uri", PROTOCOL, {"a"}),
        ("instantiates-uri:below", "https://fhir-server.dev/protocols", {"a"}),
        ("instantiates-uri", "https://fhir-server.dev/protocols", set()),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


# -- references -----------------------------------------------------------------------------


async def test_row_references(client, world):
    assert await _keys(client, world, patient=str(world["pat"])) == {"a"}
    assert await _keys(client, world, subject=f"Patient/{world['pat']}") == {"a"}
    assert await _keys(client, world, encounter=str(world["enc"])) == {"a"}
    assert await _keys(client, world, device=str(world["dev"])) == {"b"}
    assert await _keys(client, world, requester=f"Practitioner/{world['pra']}") == {"a"}
    assert await _keys(client, world, performer=f"Organization/{world['org']}") == {"a"}
    assert await _keys(
        client, world, **{"performer:Practitioner": str(world["pra"])}
    ) == {"b"}
    # more than one target type, so a bare id is ambiguous
    assert await _status_code(client, performer=str(world["pra"])) == 400


async def test_repeating_references(client, world):
    previous = f"DeviceRequest/{world['a']}"
    assert await _keys(client, world, **{"based-on": previous}) == {"b"}
    assert await _keys(client, world, **{"prior-request": previous}) == {"b"}
    assert await _status_code(client, **{"based-on": str(world["a"])}) == 400
    assert await _keys(client, world, **{"insurance:identifier": "urn:i|I-1"}) == {"a"}


async def test_chaining(client, world):
    assert await _keys(client, world, **{"encounter.status": "in-progress"}) == {"a"}
    assert await _keys(
        client, world, **{"based-on:DeviceRequest.status": "active"}
    ) == {"b"}
    assert await _keys(
        client, world, **{"prior-request:DeviceRequest.intent": "order"}
    ) == {"b"}
    assert await _keys(client, world, **{"device._id": str(world["dev"])}) == {"b"}


@pytest.mark.parametrize(
    ("key", "param", "rtype", "target"),
    [
        ("a", "patient", "Patient", "pat"),
        ("a", "encounter", "Encounter", "enc"),
        ("a", "requester", "Practitioner", "pra"),
        ("a", "performer", "Organization", "org"),
        ("b", "device", "Device", "dev"),
    ],
)
async def test_include(client, world, key, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world[key]), "_include": f"DeviceRequest:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize("param", ["based-on", "prior-request"])
async def test_include_and_revinclude_on_itself(client, world, param):
    included = await _search(
        client, {"_id": str(world["b"]), "_include": f"DeviceRequest:{param}"}
    )
    assert _of_type(included, "DeviceRequest", "include") == {world["a"]}
    reverse = await _search(
        client, {"_id": str(world["a"]), "_revinclude": f"DeviceRequest:{param}"}
    )
    assert _of_type(reverse, "DeviceRequest", "include") == {world["b"]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "pat", "patient", "a"),
        ("patients", "pat", "subject", "a"),
        ("encounters", "enc", "encounter", "a"),
        ("practitioners", "pra", "requester", "a"),
        ("practitioners", "pra", "performer", "b"),
        ("organizations", "org", "performer", "a"),
        ("devices", "dev", "device", "b"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"DeviceRequest:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "DeviceRequest", "include") == {world[expected]}


async def test_resources_that_name_a_request(client, world):
    reference = {"reference": f"DeviceRequest/{world['a']}"}
    observation = await create_observation(
        client, observation_body(basedOn=[reference])
    )
    plan = await create_care_plan(
        client, care_plan_body(activity=[{"reference": reference}])
    )
    for param, rtype, expected in (
        ("Observation:based-on", "Observation", observation),
        ("CarePlan:activity-reference", "CarePlan", plan),
    ):
        bundle = await _search(client, {"_id": str(world["a"]), "_revinclude": param})
        assert _of_type(bundle, rtype, "include") == {expected}, param
    chained = await client.get(
        f"{API}/care-plans/",
        params={"activity-reference:DeviceRequest.status": "active"},
    )
    assert chained.json()["total"] == 1, chained.text


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"DeviceRequest/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Organization/{world['org']}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


# -- result parameters and handling ---------------------------------------------------------


async def test_sort_count_and_handling(client, world):
    bundle = await _search(
        client, {"_sort": "-authored-on", "authored-on:missing": "false"}
    )
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["b"], world["a"]]
    for name in ("intent", "status", "group-identifier", "code", "instantiates-uri"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "DR-A"})
    assert post.json()["total"] == 1
