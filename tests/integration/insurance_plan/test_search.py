"""FHIR R4 search over InsurancePlan (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/insuranceplan.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.insurance_plan.support import (
    API,
    BASE,
    PLAN_IDS,
    concept,
    create_endpoint,
    create_organization,
    create_plan,
    plan_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/publication-status"
TYPE = "urn:type"


@pytest.fixture
async def world(client):
    """c  a draft plan with only an identifier
    a  active "Gold Health Plan" (aliases Gold, Zenith), medical, owned by the insurer and
       administered by the administrator, with an endpoint and a work address in Chennai
    b  retired "Silver Cover", dental, owned by the administrator, logical administrator, with
       two contacts (Mumbai and Pune) and a logical endpoint
    """
    w = {}
    w["org"] = await create_organization(client, name="Insurer Org")
    w["adm"] = await create_organization(client, name="Admin Org")
    w["ep"] = await create_endpoint(client)
    w["c"] = await create_plan(
        client,
        {
            "resourceType": "InsurancePlan",
            "status": "draft",
            "identifier": [{"value": "C-ONLY"}],
        },
    )
    w["a"] = await create_plan(
        client,
        plan_body(
            identifier=[{"system": PLAN_IDS, "value": "PLAN-A"}],
            status="active",
            type=[concept(TYPE, "medical", "Medical cover")],
            name="Gold Health Plan",
            alias=["Gold", "Zenith"],
            ownedBy={"reference": f"Organization/{w['org']}"},
            administeredBy={"reference": f"Organization/{w['adm']}"},
            endpoint=[{"reference": f"Endpoint/{w['ep']}"}],
            contact=[
                {
                    "address": {
                        "use": "work",
                        "line": ["1 Main Street"],
                        "city": "Chennai",
                        "state": "Tamil Nadu",
                        "postalCode": "600001",
                        "country": "IN",
                    }
                }
            ],
        ),
    )
    w["b"] = await create_plan(
        client,
        plan_body(
            status="retired",
            type=[concept(TYPE, "dental")],
            name="Silver Cover",
            ownedBy={"reference": f"Organization/{w['adm']}"},
            administeredBy={"identifier": {"system": "urn:o", "value": "O-9"}},
            endpoint=[{"identifier": {"system": "urn:e", "value": "E-9"}}],
            contact=[
                {"address": {"use": "billing", "city": "Mumbai", "country": "IN"}},
                {"address": {"city": "Pune"}},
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


async def _status_code(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).status_code


# -- tokens ---------------------------------------------------------------------------------


async def test_identifier_and_type(client, world):
    assert await _keys(client, world, identifier="PLAN-A") == {"a"}
    assert await _keys(client, world, identifier=f"{PLAN_IDS}|") == {"a"}
    assert await _keys(client, world, type=f"{TYPE}|dental") == {"b"}
    assert await _keys(client, world, type="medical,dental") == {"a", "b"}
    assert await _keys(client, world, **{"type:text": "medical"}) == {"a"}
    assert await _keys(client, world, **{"type:not": "dental"}) == {"a", "c"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("active", {"a"}),
        (f"{STATUS}|retired", {"b"}),
        ("urn:other|active", set()),
        ("nonsense", set()),
        ("draft,retired", {"b", "c"}),
    ],
)
async def test_status(client, world, value, expected):
    assert await _keys(client, world, status=value) == expected


# -- name and phonetic ----------------------------------------------------------------------


async def test_name_reads_name_and_alias(client, world):
    assert await _keys(client, world, name="gold health") == {"a"}
    assert await _keys(client, world, name="zen") == {"a"}  # an alias
    assert await _keys(client, world, name="health") == set()  # starts-with
    assert await _keys(client, world, **{"name:contains": "health"}) == {"a"}
    assert await _keys(client, world, **{"name:exact": "Silver Cover"}) == {"b"}
    assert await _keys(client, world, **{"name:exact": "silver cover"}) == set()
    assert await _keys(client, world, **{"name:missing": "true"}) == {"c"}


async def test_phonetic_reads_the_name_only(client, world):
    assert await _keys(client, world, phonetic="Gould") == {"a"}
    assert await _keys(client, world, phonetic="Zenith") == set()


# -- address --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("param", "value", "expected"),
    [
        ("address", "1 main", {"a"}),
        ("address", "pune", {"b"}),
        ("address-city", "chen", {"a"}),
        ("address-city", "Mumbai", {"b"}),
        ("address-city", "Pune", {"b"}),
        ("address-state", "tamil", {"a"}),
        ("address-postalcode", "600", {"a"}),
        ("address-country", "IN", {"a", "b"}),
        ("address-use", "work", {"a"}),
        ("address-use", "billing", {"b"}),
        ("address-use", "home", set()),
    ],
)
async def test_address_parameters(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


# -- references -----------------------------------------------------------------------------


async def test_references(client, world):
    assert await _keys(client, world, **{"owned-by": str(world["org"])}) == {"a"}
    assert await _keys(
        client, world, **{"owned-by": f"Organization/{world['adm']}"}
    ) == {"b"}
    assert await _keys(client, world, **{"administered-by": str(world["adm"])}) == {"a"}
    assert await _keys(
        client, world, **{"administered-by:identifier": "urn:o|O-9"}
    ) == {"b"}
    assert await _keys(client, world, endpoint=str(world["ep"])) == {"a"}
    assert await _keys(client, world, **{"endpoint:identifier": "urn:e|E-9"}) == {"b"}
    assert await _keys(client, world, **{"owned-by:missing": "true"}) == {"c"}


async def test_chaining(client, world):
    assert await _keys(client, world, **{"owned-by.name": "Insurer"}) == {"a"}
    assert await _keys(client, world, **{"administered-by.name": "Admin"}) == {"a"}
    assert await _keys(client, world, **{"endpoint.status": "active"}) == {"a"}


@pytest.mark.parametrize(
    ("param", "rtype", "key"),
    [
        ("owned-by", "Organization", "org"),
        ("administered-by", "Organization", "adm"),
        ("endpoint", "Endpoint", "ep"),
    ],
)
async def test_include(client, world, param, rtype, key):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"InsurancePlan:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("organizations", "org", "owned-by", "a"),
        ("organizations", "adm", "owned-by", "b"),
        ("organizations", "adm", "administered-by", "a"),
        ("endpoints", "ep", "endpoint", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"InsurancePlan:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "InsurancePlan", "include") == {world[expected]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"InsurancePlan/{world['a']}"}],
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
    bundle = await _search(client, {"_sort": "-_id"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["b"], world["a"], world["c"]]
    by_name = await _search(client, {"_sort": "name", "name:missing": "false"})
    assert [int(e["resource"]["id"]) for e in by_name["entry"]] == [
        world["a"],
        world["b"],
    ]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "PLAN-A"})
    assert post.json()["total"] == 1
