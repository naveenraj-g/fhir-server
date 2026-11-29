"""FHIR R4 search over List (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/list.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.list_resource.support import (
    API,
    BASE,
    EMPTY,
    LIST_IDS,
    LOINC,
    concept,
    create_encounter,
    create_list,
    create_organization,
    create_patient,
    create_practitioner,
    encounter_body,
    list_body,
)

ALL = {"a", "b", "c"}


@pytest.fixture
async def world(client):
    """c  an empty, retired list ("Allergies", 2025-12-01) with an empty reason
    a  current problem list of patient p1 in an encounter: identifier LIST-A, made by the
       practitioner, a note, an observation entry and list c as an entry
    b  current list of patient p2 made by that patient, dated 2026-03-05, with an organization
       entry and a logical entry
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["pr"] = await create_practitioner(client)
    w["org"] = await create_organization(client, name="List Org")
    w["enc"] = await create_encounter(
        client, encounter_body(subject={"reference": f"Patient/{w['p1']}"})
    )
    observation = await client.post(
        f"{API}/observations/", json={"status": "final", "code": {"text": "rate"}}
    )
    assert observation.status_code == 201, observation.text
    w["obs"] = int(observation.json()["id"])
    w["c"] = await create_list(
        client,
        list_body(
            status="retired",
            title="Allergies",
            date="2025-12-01",
            emptyReason=concept(EMPTY, "nilknown", "Nil Known"),
        ),
    )
    w["a"] = await create_list(
        client,
        list_body(
            identifier=[{"system": LIST_IDS, "value": "LIST-A"}],
            title="Problems of Zoë",
            code=concept(LOINC, "11450-4", "Problem list"),
            subject={"reference": f"Patient/{w['p1']}"},
            encounter={"reference": f"Encounter/{w['enc']}"},
            date="2026-01-15T10:00:00Z",
            source={"reference": f"Practitioner/{w['pr']}"},
            note=[{"text": "Reviewed with the patient"}],
            entry=[
                {"item": {"reference": f"Observation/{w['obs']}"}},
                {"item": {"reference": f"List/{w['c']}"}},
            ],
        ),
    )
    w["b"] = await create_list(
        client,
        list_body(
            subject={"reference": f"Patient/{w['p2']}"},
            source={"reference": f"Patient/{w['p2']}"},
            date="2026-03-05",
            title="Referrals",
            entry=[
                {"item": {"reference": f"Organization/{w['org']}"}},
                {"item": {"identifier": {"system": "urn:e", "value": "E-9"}}},
            ],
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


# -- codes, strings, dates ------------------------------------------------------------------


async def test_status(client, world):
    assert await _keys(client, world, status="current") == {"a", "b"}
    system = "http://hl7.org/fhir/list-status"
    assert await _keys(client, world, status=f"{system}|retired") == {"c"}
    assert await _keys(client, world, status="|current") == set()
    assert await _keys(client, world, status="broken") == set()
    assert await _keys(client, world, **{"status:not": "current"}) == {"c"}


async def test_date_title_and_notes(client, world):
    assert await _keys(client, world, date="2026-01-15") == {"a"}
    assert await _keys(client, world, date="lt2026") == {"c"}
    assert await _keys(client, world, date="ge2026-03-01") == {"b"}
    assert await _keys(client, world, title="problems") == {"a"}
    assert await _keys(client, world, title="zoe") == set()  # starts-with
    assert await _keys(client, world, **{"title:contains": "zoe"}) == {"a"}
    assert await _keys(client, world, **{"title:exact": "Referrals"}) == {"b"}
    assert await _keys(client, world, notes="reviewed") == {"a"}
    assert await _keys(client, world, **{"notes:contains": "patient"}) == {"a"}
    assert await _keys(client, world, **{"notes:missing": "true"}) == {"b", "c"}


# -- tokens ---------------------------------------------------------------------------------


async def test_code_empty_reason_identifier(client, world):
    assert await _keys(client, world, code=f"{LOINC}|11450-4") == {"a"}
    assert await _keys(client, world, **{"code:text": "problem"}) == {"a"}
    assert await _keys(client, world, **{"empty-reason": "nilknown"}) == {"c"}
    assert await _keys(client, world, **{"empty-reason:missing": "true"}) == {"a", "b"}
    assert await _keys(client, world, identifier="LIST-A") == {"a"}
    assert await _keys(client, world, identifier=f"{LIST_IDS}|") == {"a"}
    assert await _keys(client, world, **{"identifier:missing": "true"}) == {"b", "c"}


# -- references -----------------------------------------------------------------------------


async def test_subject_patient_source_encounter(client, world):
    p1 = f"Patient/{world['p1']}"
    assert await _keys(client, world, subject=p1) == {"a"}
    assert await _status(client, subject=str(world["p1"])) == 400  # ambiguous
    assert await _keys(client, world, patient=str(world["p2"])) == {"b"}
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"c"}
    practitioner = f"Practitioner/{world['pr']}"
    assert await _keys(client, world, source=practitioner) == {"a"}
    assert await _keys(client, world, source=f"Patient/{world['p2']}") == {"b"}
    assert await _keys(client, world, encounter=str(world["enc"])) == {"a"}
    assert await _status(client, **{"source:Organization": "1"}) == 400


async def test_item(client, world):
    assert await _keys(client, world, item=f"Observation/{world['obs']}") == {"a"}
    assert await _keys(client, world, item=f"List/{world['c']}") == {"a"}
    assert await _keys(client, world, **{"item:identifier": "urn:e|E-9"}) == {"b"}
    assert await _keys(client, world, **{"item:missing": "true"}) == {"c"}
    assert await _status(client, item=str(world["obs"])) == 400  # ambiguous


async def test_chaining(client, world):
    assert await _keys(client, world, **{"patient._id": str(world["p2"])}) == {"b"}
    assert await _keys(client, world, **{"item:Organization.name": "List"}) == {"b"}
    assert await _keys(client, world, **{"item:List.title": "Allerg"}) == {"a"}
    assert await _keys(client, world, **{"encounter._id": str(world["enc"])}) == {"a"}


@pytest.mark.parametrize(
    ("include", "rtype", "key"),
    [
        ("List:patient", "Patient", "p1"),
        ("List:encounter", "Encounter", "enc"),
        ("List:source", "Practitioner", "pr"),
        ("List:item", "Observation", "obs"),
        ("List:item", "List", "c"),
    ],
)
async def test_include(client, world, include, rtype, key):
    bundle = await _search(client, {"_id": str(world["a"]), "_include": include})
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param"),
    [
        ("patients", "p1", "List:patient"),
        ("patients", "p1", "List:subject"),
        ("encounters", "enc", "List:encounter"),
        ("practitioners", "pr", "List:source"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param):
    resp = await client.get(
        f"{API}/{route}/", params={"_id": str(world[key]), "_revinclude": param}
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "List", "include") == {world["a"]}


async def test_revinclude_item_and_provenance(client, world):
    nested = await _search(client, {"_id": str(world["c"]), "_revinclude": "List:item"})
    assert _of_type(nested, "List", "include") == {world["a"]}
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"List/{world['a']}"}],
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
    assert await _keys(client, world, status="retired", title="Referrals") == set()
    assert await _keys(client, world, colour="red") == ALL
    strict = await client.get(
        BASE + "/", params={"colour": "red"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400
    assert await _status(client, **{"status:exact": "current"}) == 400
    post = await client.post(BASE + "/_search", data={"status": "retired"})
    assert post.json()["total"] == 1
