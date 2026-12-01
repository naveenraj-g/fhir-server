"""FHIR R4 search over RequestGroup (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/requestgroup.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.request_group.support import (
    API,
    BASE,
    GROUP_IDS,
    care_plan_body,
    concept,
    create_care_plan,
    create_encounter,
    create_group,
    create_patient,
    create_practitioner,
    encounter_body,
    group_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/request-status"
PRIORITY = "http://hl7.org/fhir/request-priority"
PLAN = "https://fhir-server.dev/fhir/PlanDefinition/sepsis"
PROTOCOL = "https://fhir-server.dev/protocols/sepsis"


@pytest.fixture
async def world(client):
    """a  active urgent order set for the patient in the encounter, authored 2026-01-15 by
          the practitioner, who is also an action participant; identifier RG-A
    b  completed routine proposal of 2026-03-01; the patient takes part in its second action
          and the practitioner only in a nested one
    c  a bare draft
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["enc"] = await create_encounter(client, encounter_body())
    w["pra"] = await create_practitioner(client)
    practitioner = {"reference": f"Practitioner/{w['pra']}"}
    w["a"] = await create_group(
        client,
        group_body(
            identifier=[{"system": GROUP_IDS, "value": "RG-A"}],
            groupIdentifier={"system": GROUP_IDS, "value": "G-A"},
            priority="urgent",
            code=concept("urn:set", "sepsis", "Sepsis order set"),
            subject={"reference": f"Patient/{w['pat']}"},
            encounter={"reference": f"Encounter/{w['enc']}"},
            authoredOn="2026-01-15",
            author=practitioner,
            instantiatesCanonical=[f"{PLAN}|1.0"],
            instantiatesUri=[PROTOCOL],
            action=[{"participant": [practitioner]}],
        ),
    )
    w["b"] = await create_group(
        client,
        group_body(
            status="completed",
            intent="proposal",
            priority="routine",
            authoredOn="2026-03-01",
            action=[
                {"title": "first"},
                {
                    "participant": [{"reference": f"Patient/{w['pat']}"}],
                    "action": [{"participant": [practitioner]}],
                },
            ],
        ),
    )
    w["c"] = await create_group(client, group_body(status="draft"))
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


@pytest.mark.parametrize(
    ("param", "value", "expected"),
    [
        ("identifier", "RG-A", {"a"}),
        ("identifier", f"{GROUP_IDS}|", {"a"}),
        ("group-identifier", f"{GROUP_IDS}|G-A", {"a"}),
        ("group-identifier:missing", "true", {"b", "c"}),
        ("status", "active", {"a"}),
        ("status", f"{STATUS}|completed", {"b"}),
        ("status", "urn:other|active", set()),
        ("status", "nonsense", set()),
        ("status:not", "active", {"b", "c"}),
        ("intent", "order", {"a", "c"}),
        ("intent", "proposal", {"b"}),
        ("priority", "urgent", {"a"}),
        ("priority", f"{PRIORITY}|routine", {"b"}),
        ("priority:missing", "true", {"c"}),
        ("authored", "2026-01-15", {"a"}),
        ("authored", "ge2026-02-01", {"b"}),
        ("code", "urn:set|sepsis", {"a"}),
        ("code:text", "sepsis", {"a"}),
        ("code:missing", "true", {"b", "c"}),
        ("instantiates-canonical", PLAN, {"a"}),
        ("instantiates-canonical", f"{PLAN}|1.0", {"a"}),
        ("instantiates-canonical", f"{PLAN}|2.0", set()),
        ("instantiates-canonical", "PlanDefinition/420000", set()),
        ("instantiates-uri", PROTOCOL, {"a"}),
        ("instantiates-uri:below", "https://fhir-server.dev/protocols", {"a"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


async def test_references(client, world):
    patient, practitioner = f"Patient/{world['pat']}", f"Practitioner/{world['pra']}"
    assert await _keys(client, world, patient=str(world["pat"])) == {"a"}
    assert await _keys(client, world, subject=patient) == {"a"}
    assert await _keys(client, world, encounter=str(world["enc"])) == {"a"}
    assert await _keys(client, world, author=practitioner) == {"a"}
    assert await _keys(client, world, participant=patient) == {"b"}
    # only top-level actions are read: the nested participant of b is not found
    assert await _keys(client, world, participant=practitioner) == {"a"}
    assert await _keys(client, world, **{"participant:missing": "true"}) == {"c"}
    # several target types, so a bare id is ambiguous
    for name in ("subject", "author", "participant"):
        assert await _status_code(client, **{name: "1"}) == 400, name


async def test_chaining(client, world):
    assert await _keys(client, world, **{"encounter.status": "in-progress"}) == {"a"}
    assert await _keys(client, world, **{"patient._id": str(world["pat"])}) == {"a"}
    for name in ("author", "participant"):
        found = await _keys(
            client, world, **{f"{name}:Practitioner._id": str(world["pra"])}
        )
        assert found == {"a"}, name


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("patient", "Patient", "pat"),
        ("subject", "Patient", "pat"),
        ("encounter", "Encounter", "enc"),
        ("author", "Practitioner", "pra"),
        ("participant", "Practitioner", "pra"),
    ],
)
async def test_include(client, world, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"RequestGroup:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param", "found"),
    [
        ("patients", "pat", "patient", "a"),
        ("patients", "pat", "subject", "a"),
        ("patients", "pat", "participant", "b"),
        ("encounters", "enc", "encounter", "a"),
        ("practitioners", "pra", "author", "a"),
        ("practitioners", "pra", "participant", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, found):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"RequestGroup:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "RequestGroup", "include") == {world[found]}


async def test_care_plan_activity_names_a_request_group(client, world):
    reference = {"reference": f"RequestGroup/{world['a']}"}
    plan = await create_care_plan(
        client, care_plan_body(activity=[{"reference": reference}])
    )
    bundle = await _search(
        client,
        {"_id": str(world["a"]), "_revinclude": "CarePlan:activity-reference"},
    )
    assert _of_type(bundle, "CarePlan", "include") == {plan}

    chained = await client.get(
        f"{API}/care-plans/",
        params={"activity-reference:RequestGroup.status": "active"},
    )
    assert chained.json()["total"] == 1, chained.text
    included = await client.get(
        f"{API}/care-plans/",
        params={"_id": str(plan), "_include": "CarePlan:activity-reference"},
    )
    assert _of_type(included.json(), "RequestGroup", "include") == {world["a"]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"RequestGroup/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Practitioner/{world['pra']}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


async def test_sort_count_and_handling(client, world):
    bundle = await _search(client, {"_sort": "-authored"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids[:2] == [world["b"], world["a"]]
    for name in ("status", "intent", "priority", "identifier", "code", "participant"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "RG-A"})
    assert post.json()["total"] == 1
