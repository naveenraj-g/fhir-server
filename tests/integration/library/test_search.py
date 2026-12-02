"""FHIR R4 search over Library (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/library.html#search).

One block per search parameter, then the composites, the relatedArtifact references (chaining,
`_include`, `_revinclude`), result parameters and handling.
"""

import pytest

from tests.integration.library.support import (
    API,
    BASE,
    LIBRARY_IDS,
    LIBRARY_TYPE,
    URL,
    concept,
    create_library,
    create_organization,
    library_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/publication-status"
UCUM = "http://unitsofmeasure.org"
CONTEXT = "urn:uc"
VALUE = "urn:v"


@pytest.fixture
async def world(client):
    """c  a minimal draft logic library
    a  active "FHIRHelpers" / "FHIR Helpers of Zoë" 1.0.0, a logic library dated 2026-01-15, in
       use during 2026, identifier LIB-A, topic assessment, in India; text/cql and ELM content;
       depends on library c (by id), has b as its predecessor; use contexts: focus = opd and
       age = 18 years or more
    b  retired "ModelInfo" 2.0.0, a model definition dated 2025-06-01, open ended from
       2025-07-01; use contexts: focus = surgery and age = 5 years
    """
    w = {}
    w["c"] = await create_library(
        client, library_body(status="draft", url=f"{URL}/draft")
    )
    w["b"] = await create_library(
        client,
        library_body(
            status="retired",
            type=concept(LIBRARY_TYPE, "model-definition"),
            url=f"{URL}/model-info",
            version="2.0.0",
            name="ModelInfo",
            title="Model info",
            publisher="Other trust",
            description="Model definition",
            date="2025-06-01",
            effectivePeriod={"start": "2025-07-01"},
            content=[{"contentType": "application/xml", "data": "PG1vZGVsLz4="}],
            useContext=[
                {
                    "code": {"system": CONTEXT, "code": "focus"},
                    "valueCodeableConcept": concept(VALUE, "surgery"),
                },
                {
                    "code": {"system": CONTEXT, "code": "age"},
                    "valueQuantity": {"value": 5, "system": UCUM, "code": "a"},
                },
            ],
        ),
    )
    w["a"] = await create_library(
        client,
        library_body(
            url=f"{URL}/helpers",
            identifier=[{"system": LIBRARY_IDS, "value": "LIB-A"}],
            version="1.0.0",
            name="FHIRHelpers",
            title="FHIR Helpers of Zoë",
            publisher="Example publisher",
            description="Helper functions",
            date="2026-01-15",
            effectivePeriod={"start": "2026-01-01", "end": "2026-12-31"},
            jurisdiction=[concept("urn:iso:std:iso:3166", "IN")],
            topic=[concept("urn:topic", "assessment")],
            content=[
                {"contentType": "text/cql", "data": "bGlicmFyeQ=="},
                {"contentType": "application/elm+json", "url": f"{URL}/h.json"},
            ],
            relatedArtifact=[
                {"type": "depends-on", "resource": f"Library/{w['c']}"},
                {"type": "predecessor", "resource": f"Library/{w['b']}"},
                {"type": "derived-from", "resource": f"{URL}/model-info|2.0.0"},
                {"type": "composed-of", "resource": f"{URL}/parts"},
            ],
            useContext=[
                {
                    "code": {"system": CONTEXT, "code": "focus"},
                    "valueCodeableConcept": concept(VALUE, "opd"),
                },
                {
                    "code": {"system": CONTEXT, "code": "age"},
                    "valueRange": {"low": {"value": 18, "system": UCUM, "code": "a"}},
                },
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


async def _status(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).status_code


def _of_type(bundle: dict, rtype: str, mode: str) -> set[int]:
    return {
        int(e["resource"]["id"])
        for e in bundle.get("entry") or []
        if e["resource"]["resourceType"] == rtype and e["search"]["mode"] == mode
    }


# -- code, uri, strings ---------------------------------------------------------------------


async def test_status_and_version(client, world):
    assert await _keys(client, world, status="active") == {"a"}
    assert await _keys(client, world, status=f"{STATUS}|retired") == {"b"}
    assert await _keys(client, world, status="|active") == set()
    assert await _keys(client, world, status="broken") == set()
    assert await _keys(client, world, **{"status:not": "active"}) == {"b", "c"}
    assert await _keys(client, world, version="1.0.0") == {"a"}
    assert await _keys(client, world, version="urn:x|1.0.0") == set()
    assert await _keys(client, world, **{"version:missing": "true"}) == {"c"}


async def test_url(client, world):
    assert await _keys(client, world, url=f"{URL}/model-info") == {"b"}
    assert await _keys(client, world, url=URL) == set()
    assert await _keys(client, world, **{"url:below": URL}) == ALL
    assert await _keys(client, world, **{"url:above": f"{URL}/model-info/v2"}) == {"b"}


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"name": "fhirh"}, {"a"}),
        ({"name": "helpers"}, set()),
        ({"name:contains": "helpers"}, {"a"}),
        ({"name:exact": "ModelInfo"}, {"b"}),
        ({"name:missing": "true"}, {"c"}),
        ({"title": "fhir"}, {"a"}),
        ({"title": "zoe"}, set()),
        ({"title:contains": "zoe"}, {"a"}),
        ({"publisher": "example"}, {"a"}),
        ({"description:contains": "functions"}, {"a"}),
        ({"description:missing": "true"}, {"c"}),
    ],
)
async def test_strings(client, world, params, expected):
    assert await _keys(client, world, **params) == expected


# -- dates and tokens -----------------------------------------------------------------------


async def test_date_and_effective(client, world):
    assert await _keys(client, world, date="2026-01-15") == {"a"}
    assert await _keys(client, world, date="lt2026") == {"b"}
    assert await _keys(client, world, effective="gt2027") == {"b"}  # open ended
    assert await _keys(client, world, effective="2026") == {"a"}
    assert await _keys(client, world, **{"effective:missing": "true"}) == {"c"}


async def test_identifier_jurisdiction_topic_type(client, world):
    assert await _keys(client, world, identifier="LIB-A") == {"a"}
    assert await _keys(client, world, identifier=f"{LIBRARY_IDS}|") == {"a"}
    assert await _keys(client, world, jurisdiction="IN") == {"a"}
    assert await _keys(client, world, topic="urn:topic|assessment") == {"a"}
    assert await _keys(client, world, **{"topic:missing": "true"}) == {"b", "c"}
    assert await _keys(client, world, type="logic-library") == {"a", "c"}
    assert await _keys(client, world, type=f"{LIBRARY_TYPE}|model-definition") == {"b"}
    assert await _keys(client, world, **{"type:not": "logic-library"}) == {"b"}


async def test_content_type(client, world):
    assert await _keys(client, world, **{"content-type": "text/cql"}) == {"a"}
    assert await _keys(client, world, **{"content-type": "application/xml"}) == {"b"}
    assert await _keys(client, world, **{"content-type": "application/elm+json"}) == {
        "a"
    }
    assert await _keys(client, world, **{"content-type:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"content-type:not": "text/cql"}) == {"b", "c"}


async def test_context(client, world):
    assert await _keys(client, world, context=f"{VALUE}|surgery") == {"b"}
    assert await _keys(client, world, **{"context-type": f"{CONTEXT}|age"}) == {
        "a",
        "b",
    }
    assert await _keys(client, world, **{"context-quantity": f"5|{UCUM}|a"}) == {"b"}
    assert await _keys(client, world, **{"context-quantity": f"gt60|{UCUM}|a"}) == {"a"}


# -- composites -----------------------------------------------------------------------------


async def test_composites_pair_the_same_use_context(client, world):
    pair = "context-type-value"
    assert await _keys(client, world, **{pair: f"focus${VALUE}|opd"}) == {"a"}
    assert await _keys(client, world, **{pair: f"age${VALUE}|opd"}) == set()
    quantity = "context-type-quantity"
    assert await _keys(client, world, **{quantity: f"age$5|{UCUM}|a"}) == {"b"}
    assert await _keys(client, world, **{quantity: f"focus$5|{UCUM}|a"}) == set()
    assert await _status(client, **{pair: "focus"}) == 400
    assert await _status(client, **{quantity: "age$old"}) == 400
    assert await _status(client, **{f"{pair}:not": "focus$x"}) == 400


# -- relatedArtifact references -------------------------------------------------------------


@pytest.mark.parametrize(
    ("param", "value_key"),
    [("depends-on", "c"), ("predecessor", "b")],
)
async def test_reference_to_a_library_here(client, world, param, value_key):
    target = world[value_key]
    assert await _keys(client, world, **{param: f"Library/{target}"}) == {"a"}
    assert await _keys(client, world, **{f"{param}:Library": str(target)}) == {"a"}
    assert await _keys(client, world, **{f"{param}:Library._id": str(target)}) == {"a"}
    # a bare id is ambiguous: the target can be any resource type
    assert await _status(client, **{param: str(target)}) == 400
    assert await _keys(client, world, **{f"{param}:missing": "false"}) == {"a"}


async def test_reference_by_canonical_url(client, world):
    # `url|version` is found by itself and by the unversioned url
    assert await _keys(
        client, world, **{"derived-from": f"{URL}/model-info|2.0.0"}
    ) == {"a"}
    assert await _keys(client, world, **{"derived-from": f"{URL}/model-info"}) == {"a"}
    assert await _keys(client, world, **{"composed-of": f"{URL}/parts"}) == {"a"}
    assert await _keys(client, world, **{"successor:missing": "true"}) == ALL


async def test_chaining_through_a_related_library(client, world):
    assert await _keys(client, world, **{"predecessor:Library.status": "retired"}) == {
        "a"
    }
    assert await _keys(client, world, **{"depends-on:Library.status": "draft"}) == {"a"}
    assert (
        await _keys(client, world, **{"depends-on:Library.status": "active"}) == set()
    )


async def test_include_and_revinclude(client, world):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": "Library:predecessor"}
    )
    assert _of_type(bundle, "Library", "include") == {world["b"]}
    bundle = await _search(
        client, {"_id": str(world["b"]), "_revinclude": "Library:predecessor"}
    )
    assert _of_type(bundle, "Library", "include") == {world["a"]}
    bundle = await _search(
        client, {"_id": str(world["c"]), "_revinclude": "Library:depends-on"}
    )
    assert _of_type(bundle, "Library", "include") == {world["a"]}


async def test_entry_full_url_uses_the_route(client, world):
    bundle = await _search(client, {"_id": str(world["a"])})
    assert bundle["entry"][0]["fullUrl"].endswith(f"/libraries/{world['a']}")


async def test_revinclude_provenance(client, world):
    organization = await create_organization(client)
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Library/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Organization/{organization}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


# -- result parameters and handling ---------------------------------------------------------


async def test_unsearched_elements_are_unknown_parameters(client, world):
    assert await _keys(client, world, subtitle="x") == ALL  # ignored: R4 defines none
    strict = await client.get(
        BASE + "/", params={"subtitle": "x"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400


async def test_sort_count_and_handling(client, world):
    for name in (
        "composed-of",
        "content-type",
        "date",
        "depends-on",
        "derived-from",
        "effective",
        "identifier",
        "jurisdiction",
        "name",
        "predecessor",
        "publisher",
        "status",
        "successor",
        "title",
        "topic",
        "type",
        "url",
        "version",
    ):
        assert await _status(client, _sort=name) == 200, name
    bundle = await _search(client, {"_sort": "date", "date:missing": "false"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["b"], world["a"]]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, status="active", version="2.0.0") == set()
    assert await _status(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"status": "draft"})
    assert post.json()["total"] == 1
