"""FHIR R4 search over Linkage (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/linkage.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.linkage.support import (
    API,
    BASE,
    create_linkage,
    create_targets,
    item,
    linkage_body,
)

ALL = {"a", "b", "c"}


@pytest.fixture
async def world(client):
    """a  authored by the practitioner; source: the patient, alternate: the practitioner
    b  authored by the organization; source: the organization, historical: the patient
    c  no author; one alternate item named by a logical identifier
    """
    w = await create_targets(client)
    patient = {"reference": f"Patient/{w['patient']}"}
    prac = {"reference": f"Practitioner/{w['practitioner']}"}
    org = {"reference": f"Organization/{w['organization']}"}
    w["a"] = await create_linkage(
        client,
        linkage_body(
            active=True,
            author=prac,
            item=[item("source", patient), item("alternate", prac)],
        ),
    )
    w["b"] = await create_linkage(
        client,
        linkage_body(
            author=org, item=[item("source", org), item("historical", patient)]
        ),
    )
    w["c"] = await create_linkage(
        client,
        linkage_body(
            item=[
                item(
                    "alternate",
                    {"identifier": {"system": "urn:fhir-server:ids", "value": "X"}},
                )
            ]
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


def _of_type(bundle: dict, rtype: str, mode: str) -> set[int]:
    return {
        int(e["resource"]["id"])
        for e in bundle.get("entry") or []
        if e["resource"]["resourceType"] == rtype and e["search"]["mode"] == mode
    }


async def _status_code(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).status_code


@pytest.mark.parametrize(
    ("param", "rtype", "target", "expected"),
    [
        ("author", "Practitioner", "practitioner", {"a"}),
        ("author", "Organization", "organization", {"b"}),
        ("item", "Patient", "patient", {"a", "b"}),
        ("item", "Practitioner", "practitioner", {"a"}),
        ("item", "Organization", "organization", {"b"}),
        ("source", "Patient", "patient", {"a"}),
        ("source", "Organization", "organization", {"b"}),
        ("source", "Practitioner", "practitioner", set()),  # only an alternate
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


async def test_bare_ids(client, world):
    # author has several target types, and item / source are Reference(Any)
    assert await _status_code(client, author=str(world["practitioner"])) == 400
    assert await _status_code(client, item=str(world["patient"])) == 400
    assert await _status_code(client, source=str(world["patient"])) == 400


async def test_missing_reference(client, world):
    assert await _keys(client, world, **{"author:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"author:missing": "false"}) == {"a", "b"}
    # every linkage has items; only a and b have a `source` item that names a record
    assert await _keys(client, world, **{"item:missing": "true"}) == set()
    assert await _keys(client, world, **{"source:missing": "true"}) == {"c"}


async def test_identifier_modifier(client, world):
    value = "urn:fhir-server:ids|X"
    assert await _keys(client, world, **{"item:identifier": value}) == {"c"}
    assert await _keys(client, world, **{"source:identifier": value}) == set()


async def test_a_type_is_part_of_the_reference_match(client, world):
    wrong = f"Organization/{world['practitioner']}"
    assert await _keys(client, world, author=wrong) == set()
    assert await _keys(client, world, item=wrong) == set()


@pytest.mark.parametrize(
    ("param", "rtype", "target", "linkage"),
    [
        ("author", "Practitioner", "practitioner", "a"),
        ("author", "Organization", "organization", "b"),
        ("item", "Patient", "patient", "a"),
        ("source", "Patient", "patient", "a"),
        ("source", "Organization", "organization", "b"),
    ],
)
async def test_include(client, world, param, rtype, target, linkage):
    bundle = await _search(
        client, {"_id": str(world[linkage]), "_include": f"Linkage:{param}"}
    )
    assert world[target] in _of_type(bundle, rtype, "include")


async def test_source_include_leaves_out_the_other_item_types(client, world):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": "Linkage:source"}
    )
    assert _of_type(bundle, "Practitioner", "include") == set()  # a mere alternate
    assert _of_type(bundle, "Patient", "include") == {world["patient"]}


@pytest.mark.parametrize(
    ("route", "key", "expected"),
    [
        ("practitioners", "practitioner", {"a"}),
        ("organizations", "organization", {"b"}),
    ],
)
async def test_revinclude_author(client, world, route, key, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": "Linkage:author"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Linkage", "include") == {world[k] for k in expected}


async def test_entry_full_url_uses_the_route(client, world):
    bundle = await _search(client, {"_id": str(world["a"])})
    assert bundle["entry"][0]["fullUrl"].endswith(f"/linkages/{world['a']}")


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Linkage/{world['a']}"}],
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
    for name in ("author", "item", "source"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"author:exact": "x"}) == 400
    post = await client.post(
        BASE + "/_search", data={"author": f"Practitioner/{world['practitioner']}"}
    )
    assert post.json()["total"] == 1
