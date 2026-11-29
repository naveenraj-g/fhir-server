"""FHIR R4 search over AuditEvent (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/auditevent.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.audit_event.support import (
    API,
    BASE,
    TYPE,
    audit_event_body,
    create_audit_event,
    create_organization,
    create_patient,
    create_practitioner,
)

ALL = {"a", "b", "c"}
ACTION = "http://hl7.org/fhir/audit-event-action"
OUTCOME = "http://hl7.org/fhir/audit-event-outcome"
REST = "http://hl7.org/fhir/restful-interaction"
ROLE = "http://terminology.hl7.org/CodeSystem/object-role"
POLICY = "https://fhir-server.dev/fhir/policy"


@pytest.fixture
async def world(client):
    """c  a minimal login event recorded 2025-12-01: no action, only an unnamed agent
    a  a successful read by the practitioner (agent) of patient p1's record (entity), detected
       by the organization: subtype, agent role / name / altId / address / policy, site, entity
       type / role / name, and an observation as a second entity
    b  a failed delete by patient p2 (agent), detected by the practitioner, 2026-03-05, with a
       logical entity
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["pr"] = await create_practitioner(client)
    w["org"] = await create_organization(client, name="Audit Org")
    observation = await client.post(
        f"{API}/observations/", json={"status": "final", "code": {"text": "rate"}}
    )
    assert observation.status_code == 201, observation.text
    w["obs"] = int(observation.json()["id"])
    w["c"] = await create_audit_event(
        client,
        audit_event_body(
            type={"system": TYPE, "code": "110114", "display": "User Authentication"},
            recorded="2025-12-01T00:00:00Z",
        ),
    )
    w["a"] = await create_audit_event(
        client,
        audit_event_body(
            subtype=[{"system": REST, "code": "read"}],
            action="R",
            outcome="0",
            agent=[
                {
                    "role": [{"coding": [{"system": "urn:r", "code": "PROV"}]}],
                    "who": {"reference": f"Practitioner/{w['pr']}"},
                    "altId": "A-77",
                    "name": "Zoë Example",
                    "requestor": True,
                    "policy": [f"{POLICY}/access/read"],
                    "network": {"address": "192.0.2.10", "type": "2"},
                }
            ],
            source={
                "site": "Cloud",
                "observer": {"reference": f"Organization/{w['org']}"},
            },
            entity=[
                {
                    "what": {"reference": f"Patient/{w['p1']}"},
                    "type": {"system": "urn:t", "code": "1"},
                    "role": {"system": ROLE, "code": "1"},
                    "name": "Patient record",
                },
                {"what": {"reference": f"Observation/{w['obs']}"}},
            ],
        ),
    )
    w["b"] = await create_audit_event(
        client,
        audit_event_body(
            action="D",
            outcome="8",
            recorded="2026-03-05T12:00:00Z",
            agent=[{"who": {"reference": f"Patient/{w['p2']}"}, "requestor": True}],
            source={"observer": {"reference": f"Practitioner/{w['pr']}"}},
            entity=[{"what": {"identifier": {"system": "urn:e", "value": "E-9"}}}],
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


async def _status(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).status_code


# -- codes and date -------------------------------------------------------------------------


async def test_action_and_outcome(client, world):
    assert await _keys(client, world, action="R") == {"a"}
    assert await _keys(client, world, action=f"{ACTION}|D") == {"b"}
    assert await _keys(client, world, action="|R") == set()
    assert await _keys(client, world, action="Z") == set()
    assert await _keys(client, world, action="R,D") == {"a", "b"}
    assert await _keys(client, world, **{"action:missing": "true"}) == {"c"}
    assert await _keys(client, world, outcome=f"{OUTCOME}|8") == {"b"}
    assert await _keys(client, world, **{"outcome:not": "0"}) == {"b", "c"}


async def test_date(client, world):
    assert await _keys(client, world, date="2026-01-15") == {"a"}
    assert await _keys(client, world, date="lt2026") == {"c"}
    assert await _keys(client, world, date="ge2026-03-01") == {"b"}


# -- tokens ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"type": f"{TYPE}|rest"}, {"a", "b"}),
        ({"type:text": "user auth"}, {"c"}),
        ({"subtype": f"{REST}|read"}, {"a"}),
        ({"agent-role": "urn:r|PROV"}, {"a"}),
        ({"altid": "A-77"}, {"a"}),
        ({"altid": "urn:x|A-77"}, set()),
        ({"site": "Cloud"}, {"a"}),
        ({"site": "cloud"}, set()),
        ({"entity-type": "urn:t|1"}, {"a"}),
        ({"entity-role": f"{ROLE}|1"}, {"a"}),
        ({"entity-role:missing": "true"}, {"b", "c"}),
    ],
)
async def test_tokens(client, world, params, expected):
    assert await _keys(client, world, **params) == expected


# -- strings and uri ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"agent-name": "zoe"}, {"a"}),
        ({"agent-name:contains": "example"}, {"a"}),
        ({"agent-name:exact": "zoe example"}, set()),
        ({"address": "192.0.2"}, {"a"}),
        ({"entity-name": "patient"}, {"a"}),
        ({"entity-name:missing": "true"}, {"b", "c"}),
        ({"policy": f"{POLICY}/access/read"}, {"a"}),
        ({"policy": f"{POLICY}/access"}, set()),
        ({"policy:below": f"{POLICY}/access"}, {"a"}),
        ({"policy:above": f"{POLICY}/access/read/today"}, {"a"}),
    ],
)
async def test_strings_and_policy(client, world, params, expected):
    assert await _keys(client, world, **params) == expected


# -- references -----------------------------------------------------------------------------


async def test_agent_source_entity(client, world):
    practitioner = f"Practitioner/{world['pr']}"
    assert await _keys(client, world, agent=practitioner) == {"a"}
    assert await _keys(client, world, source=practitioner) == {"b"}
    assert await _keys(client, world, source=f"Organization/{world['org']}") == {"a"}
    assert await _keys(client, world, entity=f"Observation/{world['obs']}") == {"a"}
    assert await _keys(client, world, **{"entity:identifier": "urn:e|E-9"}) == {"b"}
    assert await _keys(client, world, **{"agent:missing": "true"}) == {"c"}
    assert await _status(client, agent=str(world["pr"])) == 400  # ambiguous
    assert await _status(client, **{"agent:Location": "1"}) == 400


async def test_patient_reads_agents_and_entities(client, world):
    assert await _keys(client, world, patient=str(world["p1"])) == {"a"}  # entity
    assert await _keys(client, world, patient=str(world["p2"])) == {"b"}  # agent
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"c"}


async def test_chaining(client, world):
    assert await _keys(client, world, **{"patient._id": str(world["p2"])}) == {"b"}
    assert await _keys(client, world, **{"source:Organization.name": "Audit"}) == {"a"}
    assert await _keys(client, world, **{"entity:Observation.code:text": "rate"}) == {
        "a"
    }


@pytest.mark.parametrize(
    ("key", "include", "rtype", "target"),
    [
        ("a", "AuditEvent:patient", "Patient", "p1"),
        ("b", "AuditEvent:patient", "Patient", "p2"),
        ("a", "AuditEvent:agent", "Practitioner", "pr"),
        ("a", "AuditEvent:source", "Organization", "org"),
        ("a", "AuditEvent:entity", "Observation", "obs"),
    ],
)
async def test_include(client, world, key, include, rtype, target):
    bundle = await _search(client, {"_id": str(world[key]), "_include": include})
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "p1", "AuditEvent:patient", "a"),
        ("patients", "p2", "AuditEvent:agent", "b"),
        ("practitioners", "pr", "AuditEvent:agent", "a"),
        ("practitioners", "pr", "AuditEvent:source", "b"),
        ("organizations", "org", "AuditEvent:source", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/", params={"_id": str(world[key]), "_revinclude": param}
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "AuditEvent", "include") == {world[expected]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"AuditEvent/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Practitioner/{world['pr']}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


# -- result parameters and handling ---------------------------------------------------------


async def test_sort_count_and_handling(client, world):
    bundle = await _search(client, {"_sort": "date"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["c"], world["a"], world["b"]]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, action="R", outcome="8") == set()
    assert await _keys(client, world, colour="red") == ALL
    strict = await client.get(
        BASE + "/", params={"colour": "red"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400
    assert await _status(client, **{"action:exact": "R"}) == 400
    post = await client.post(BASE + "/_search", data={"action": "R"})
    assert post.json()["total"] == 1
