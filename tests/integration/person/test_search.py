"""FHIR R4 search over Person (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/person.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.person.support import (
    API,
    BASE,
    PERSON_IDS,
    create_person,
    create_targets,
    person_body,
)

ALL = {"a", "b", "c"}
GENDER = "http://hl7.org/fhir/administrative-gender"


@pytest.fixture
async def world(client):
    """a  Peter Chalmers (male, 1974-12-25, phone, email, a home address), managed by the
          organization and linked to the patient, practitioner, related person and another
          person; identifier P-A
    b  Mary Windsor (female, born 1990, a work address in Boston)
    c  nothing at all
    """
    w = await create_targets(client)
    w["a"] = await create_person(
        client,
        person_body(
            identifier=[{"system": PERSON_IDS, "value": "P-A"}],
            name=[{"family": "Chalmers", "given": ["Peter"]}],
            telecom=[
                {"system": "phone", "value": "555-9988", "use": "mobile"},
                {"system": "email", "value": "peter@fhir-server.dev", "use": "work"},
            ],
            gender="male",
            birthDate="1974-12-25",
            address=[
                {
                    "use": "home",
                    "line": ["534 Erewhon St"],
                    "city": "PleasantVille",
                    "state": "Vic",
                    "postalCode": "3999",
                    "country": "AU",
                }
            ],
            managingOrganization={"reference": f"Organization/{w['organization']}"},
            link=[
                {"target": {"reference": f"Patient/{w['patient']}"}},
                {"target": {"reference": f"Practitioner/{w['practitioner']}"}},
                {"target": {"reference": f"RelatedPerson/{w['related']}"}},
                {"target": {"reference": f"Person/{w['person']}"}},
            ],
        ),
    )
    w["b"] = await create_person(
        client,
        person_body(
            name=[{"family": "Windsor", "given": ["Mary"]}],
            gender="female",
            birthDate="1990",
            address=[{"use": "work", "city": "Boston", "state": "MA"}],
        ),
    )
    w["c"] = await create_person(client, person_body())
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
        ("identifier", "P-A", {"a"}),
        ("identifier", f"{PERSON_IDS}|", {"a"}),
        ("name", "chal", {"a"}),
        ("name", "mary", {"b"}),
        ("name:exact", "Windsor", {"b"}),
        ("name:contains", "alme", {"a"}),
        ("phonetic", "Chalmurs", {"a"}),
        ("gender", "male", {"a"}),
        ("gender", f"{GENDER}|female", {"b"}),
        ("gender", "urn:other|male", set()),
        ("gender", "nonsense", set()),
        ("gender:missing", "true", {"c"}),
        ("birthdate", "1974-12-25", {"a"}),
        ("birthdate", "1990", {"b"}),
        ("birthdate", "lt1980", {"a"}),
        ("telecom", "555-9988", {"a"}),
        ("phone", "555-9988", {"a"}),
        ("phone", "peter@fhir-server.dev", set()),
        ("email", "peter@fhir-server.dev", {"a"}),
        ("telecom", "mobile|555-9988", {"a"}),
        ("address", "erewhon", set()),  # starts-with on each part
        ("address", "534 Ere", {"a"}),
        ("address-city", "pleasant", {"a"}),
        ("address-state", "ma", {"b"}),
        ("address-postalcode", "3999", {"a"}),
        ("address-country", "AU", {"a"}),
        ("address-use", "work", {"b"}),
        ("address:missing", "true", {"c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("organization", "Organization", "organization"),
        ("patient", "Patient", "patient"),
        ("practitioner", "Practitioner", "practitioner"),
        ("relatedperson", "RelatedPerson", "related"),
    ],
)
async def test_single_type_references(client, world, param, rtype, target):
    assert await _keys(client, world, **{param: str(world[target])}) == {"a"}
    assert await _keys(client, world, **{param: f"{rtype}/{world[target]}"}) == {"a"}
    assert await _keys(client, world, **{f"{param}:missing": "false"}) == {"a"}
    chained = {f"{param}._id": str(world[target])}
    assert await _keys(client, world, **chained) == {"a"}


@pytest.mark.parametrize(
    ("rtype", "target"),
    [
        ("Patient", "patient"),
        ("Practitioner", "practitioner"),
        ("RelatedPerson", "related"),
        ("Person", "person"),
    ],
)
async def test_link(client, world, rtype, target):
    assert await _keys(client, world, link=f"{rtype}/{world[target]}") == {"a"}
    typed = {f"link:{rtype}": str(world[target])}
    assert await _keys(client, world, **typed) == {"a"}
    chained = {f"link:{rtype}._id": str(world[target])}
    assert await _keys(client, world, **chained) == {"a"}
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"Person:link:{rtype}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


async def test_a_bare_link_id_is_ambiguous(client, world):
    assert await _status_code(client, link=str(world["patient"])) == 400


async def test_a_type_is_part_of_the_link_match(client, world):
    assert await _keys(client, world, link=f"Practitioner/{world['patient']}") == set()
    assert await _keys(client, world, patient=str(world["practitioner"])) == set()


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("organization", "Organization", "organization"),
        ("patient", "Patient", "patient"),
        ("practitioner", "Practitioner", "practitioner"),
        ("relatedperson", "RelatedPerson", "related"),
    ],
)
async def test_include(client, world, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"Person:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param"),
    [
        ("organizations", "organization", "organization"),
        ("patients", "patient", "patient"),
        ("patients", "patient", "link"),
        ("practitioners", "practitioner", "practitioner"),
        ("practitioners", "practitioner", "link"),
        ("related-persons", "related", "relatedperson"),
        ("related-persons", "related", "link"),
        ("persons", "person", "link"),
    ],
)
async def test_revinclude(client, world, route, key, param):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"Person:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Person", "include") == {world["a"]}


async def test_entry_full_url_uses_the_route(client, world):
    bundle = await _search(client, {"_id": str(world["a"])})
    assert bundle["entry"][0]["fullUrl"].endswith(f"/persons/{world['a']}")


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Person/{world['a']}"}],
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
        "address-city",
        "birthdate",
        "gender",
        "identifier",
        "link",
        "name",
        "organization",
        "patient",
    ):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 4  # a, b, c and the linked one
    assert await _keys(client, world, colour="red") == ALL
    assert await _keys(client, world, active="true") == ALL  # R4 has no `active`
    assert await _status_code(client, **{"gender:exact": "male"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "P-A"})
    assert post.json()["total"] == 1
