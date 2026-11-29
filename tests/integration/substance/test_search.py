"""FHIR R4 search over Substance (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/substance.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.substance.support import (
    API,
    BASE,
    CATEGORY,
    CONTAINER_IDS,
    SCT,
    SUBSTANCE_IDS,
    UCUM,
    V2_0203,
    create_substance,
    ml,
    substance_body,
)

ALL = {"a", "b", "c"}


@pytest.fixture
async def world(client):
    """c  a bare component ("Water")
    a  active drug: SNOMED code, an identifier, two containers (500 mL expiring 2028-12-31 in
       BOX-1; 50 mL expiring 2026-03 in BOX-2), made of c and of "Sodium chloride"
    b  inactive allergen with one container of 2 g, no expiry, and a logical ingredient
    """
    w = {}
    w["c"] = await create_substance(client, substance_body(code={"text": "Water"}))
    w["a"] = await create_substance(
        client,
        substance_body(
            identifier=[
                {
                    "system": SUBSTANCE_IDS,
                    "value": "A-1",
                    "type": {
                        "coding": [{"system": V2_0203, "code": "FILL"}],
                        "text": "Stock code",
                    },
                }
            ],
            status="active",
            category=[{"coding": [{"system": CATEGORY, "code": "drug"}]}],
            code={
                "coding": [{"system": SCT, "code": "387390002", "display": "Saline"}]
            },
            instance=[
                {
                    "identifier": {"system": CONTAINER_IDS, "value": "BOX-1"},
                    "expiry": "2028-12-31",
                    "quantity": ml(500),
                },
                {
                    "identifier": {"system": CONTAINER_IDS, "value": "BOX-2"},
                    "expiry": "2026-03",
                    "quantity": ml(50),
                },
            ],
            ingredient=[
                {"substanceReference": {"reference": f"Substance/{w['c']}"}},
                {"substanceCodeableConcept": {"text": "Sodium chloride"}},
            ],
        ),
    )
    w["b"] = await create_substance(
        client,
        substance_body(
            status="inactive",
            category=[{"coding": [{"system": CATEGORY, "code": "allergen"}]}],
            code={"text": "Peanut protein"},
            instance=[
                {"quantity": {"value": 2, "unit": "g", "system": UCUM, "code": "g"}}
            ],
            ingredient=[
                {
                    "substanceReference": {
                        "identifier": {"system": "urn:s", "value": "9"}
                    }
                }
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


# -- tokens ---------------------------------------------------------------------------------


async def test_status(client, world):
    assert await _keys(client, world, status="active") == {"a"}
    system = "http://hl7.org/fhir/substance-status"
    assert await _keys(client, world, status=f"{system}|inactive") == {"b"}
    assert await _keys(client, world, status="|active") == set()
    assert await _keys(client, world, status="broken") == set()
    assert await _keys(client, world, **{"status:not": "active"}) == {"b", "c"}
    assert await _keys(client, world, **{"status:missing": "true"}) == {"c"}


async def test_category(client, world):
    assert await _keys(client, world, category="drug") == {"a"}
    assert await _keys(client, world, category=f"{CATEGORY}|allergen") == {"b"}
    assert await _keys(client, world, category="urn:x|drug") == set()
    assert await _keys(client, world, **{"category:not": "drug"}) == {"b", "c"}
    assert await _keys(client, world, **{"category:missing": "true"}) == {"c"}


async def test_code_reads_the_substance_and_its_ingredients(client, world):
    assert await _keys(client, world, code=f"{SCT}|387390002") == {"a"}
    assert await _keys(client, world, **{"code:text": "saline"}) == {"a"}
    assert await _keys(client, world, **{"code:text": "sodium"}) == {"a"}
    assert await _keys(client, world, **{"code:text": "peanut"}) == {"b"}


async def test_identifiers(client, world):
    assert await _keys(client, world, identifier="A-1") == {"a"}
    assert await _keys(client, world, identifier="BOX-1") == set()  # a container's
    of_type = f"{V2_0203}|FILL|A-1"
    assert await _keys(client, world, **{"identifier:of-type": of_type}) == {"a"}
    assert await _keys(client, world, **{"identifier:text": "stock"}) == {"a"}
    found = await _keys(client, world, **{"container-identifier": "BOX-2"})
    assert found == {"a"}
    system = {"container-identifier": f"{CONTAINER_IDS}|"}
    assert await _keys(client, world, **system) == {"a"}
    missing = {"container-identifier:missing": "true"}
    assert await _keys(client, world, **missing) == {"b", "c"}


# -- expiry and quantity --------------------------------------------------------------------


async def test_expiry(client, world):
    assert await _keys(client, world, expiry="2028-12-31") == {"a"}
    assert await _keys(client, world, expiry="2026") == {"a"}  # the 2026-03 container
    assert await _keys(client, world, expiry="2027") == set()
    assert await _keys(client, world, expiry="gt2028") == set()
    assert await _keys(client, world, expiry="lt2027-01-01") == {"a"}
    assert await _keys(client, world, **{"expiry:missing": "true"}) == {"b", "c"}


async def test_quantity(client, world):
    assert await _keys(client, world, quantity="500") == {"a"}
    assert await _keys(client, world, quantity="50") == {"a"}
    assert await _keys(client, world, quantity="lt10") == {"b"}
    assert await _keys(client, world, quantity=f"ge2|{UCUM}|g") == {"b"}
    assert await _keys(client, world, quantity="500||mL") == {"a"}
    assert await _keys(client, world, quantity=f"500|{UCUM}|g") == set()
    assert await _keys(client, world, **{"quantity:missing": "true"}) == {"c"}
    assert await _status(client, quantity="abc") == 400


# -- substance-reference --------------------------------------------------------------------


async def test_substance_reference(client, world):
    target = world["c"]
    for value in (str(target), f"Substance/{target}"):
        assert await _keys(client, world, **{"substance-reference": value}) == {"a"}
    typed = {"substance-reference:Substance": str(target)}
    assert await _keys(client, world, **typed) == {"a"}
    logical = {"substance-reference:identifier": "urn:s|9"}
    assert await _keys(client, world, **logical) == {"b"}
    missing = {"substance-reference:missing": "true"}
    assert await _keys(client, world, **missing) == {"c"}
    assert await _status(client, **{"substance-reference:Patient": "1"}) == 400


async def test_chain_include_and_revinclude_between_substances(client, world):
    chained = {"substance-reference.code:text": "water"}
    assert await _keys(client, world, **chained) == {"a"}
    bundle = await _search(
        client,
        {"_id": str(world["a"]), "_include": "Substance:substance-reference"},
    )
    assert _of_type(bundle, "Substance", "include") == {world["c"]}
    reverse = await _search(
        client,
        {"_id": str(world["c"]), "_revinclude": "Substance:substance-reference"},
    )
    assert _of_type(reverse, "Substance", "include") == {world["a"]}


async def test_other_resources_follow_a_substance(client, world):
    """A Medication and a Specimen made of / taken from the substance: chain, `_include` and
    `_revinclude` work from both sides."""
    ref = {"reference": f"Substance/{world['a']}"}
    medication = (
        await client.post(
            f"{API}/medications/", json={"ingredient": [{"itemReference": ref}]}
        )
    ).json()
    specimen = (await client.post(f"{API}/specimens/", json={"subject": ref})).json()

    for route, param, rtype, resource in (
        ("medications", "ingredient", "Medication", medication),
        ("specimens", "subject", "Specimen", specimen),
    ):
        chain = {f"{param}:Substance.status": "active"}
        found = await client.get(f"{API}/{route}/", params=chain)
        assert found.status_code == 200, found.text
        assert _of_type(found.json(), rtype, "match") == {int(resource["id"])}
        included = await client.get(
            f"{API}/{route}/", params={"_include": f"{rtype}:{param}"}
        )
        assert _of_type(included.json(), "Substance", "include") == {world["a"]}
        reverse = await _search(
            client, {"_id": str(world["a"]), "_revinclude": f"{rtype}:{param}"}
        )
        assert _of_type(reverse, rtype, "include") == {int(resource["id"])}


# -- result parameters and handling ---------------------------------------------------------


async def test_sort_count_summary(client, world):
    bundle = await _search(client, {"_sort": "quantity", "quantity:missing": "false"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["b"], world["a"]]  # 2 g sorts before 50 mL
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    summary = await _search(client, {"_id": str(world["a"]), "_summary": "true"})
    assert "code" in summary["entry"][0]["resource"]


async def test_and_or_and_handling(client, world):
    assert await _keys(client, world, status="active,inactive") == {"a", "b"}
    assert await _keys(client, world, status="active", category="allergen") == set()
    assert await _keys(client, world, colour="red") == ALL
    strict = await client.get(
        BASE + "/", params={"colour": "red"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400
    assert await _status(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"category": "drug"})
    assert post.json()["total"] == 1
