"""FHIR R4 search over ChargeItemDefinition (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/chargeitemdefinition.html#search).

One block per search parameter, then the composites, `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.charge_item_definition.support import (
    API,
    BASE,
    DEFINITION_IDS,
    URL,
    concept,
    create_definition,
    create_organization,
    definition_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/publication-status"
UCUM = "http://unitsofmeasure.org"
CONTEXT = "urn:uc"
VALUE = "urn:v"


@pytest.fixture
async def world(client):
    """c  a minimal draft definition
    a  active "Consultation tariff of Zoë" 1.0 in India, dated 2026-01-15, in use during 2026,
       identifier CID-A; use contexts: focus = opd, and age = 18 years or more
    b  retired "Surgery tariff" 2.0, dated 2025-06-01, open ended from 2025-07-01; use contexts:
       focus = surgery, and age = 5 years
    """
    w = {}
    w["c"] = await create_definition(
        client, definition_body(status="draft", url=f"{URL}/draft")
    )
    w["a"] = await create_definition(
        client,
        definition_body(
            url=f"{URL}/consultation",
            identifier=[{"system": DEFINITION_IDS, "value": "CID-A"}],
            version="1.0",
            title="Consultation tariff of Zoë",
            publisher="Example hospital",
            description="Outpatient pricing",
            date="2026-01-15",
            effectivePeriod={"start": "2026-01-01", "end": "2026-12-31"},
            jurisdiction=[concept("urn:iso:std:iso:3166", "IN")],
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
    w["b"] = await create_definition(
        client,
        definition_body(
            status="retired",
            url=f"{URL}/surgery",
            version="2.0",
            title="Surgery tariff",
            publisher="Other trust",
            description="Theatre pricing",
            date="2025-06-01",
            effectivePeriod={"start": "2025-07-01"},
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


# -- code, uri, strings ---------------------------------------------------------------------


async def test_status_and_version(client, world):
    assert await _keys(client, world, status="active") == {"a"}
    assert await _keys(client, world, status=f"{STATUS}|retired") == {"b"}
    assert await _keys(client, world, status="|active") == set()
    assert await _keys(client, world, status="broken") == set()
    assert await _keys(client, world, **{"status:not": "active"}) == {"b", "c"}
    assert await _keys(client, world, version="1.0") == {"a"}
    assert await _keys(client, world, version="urn:x|1.0") == set()
    assert await _keys(client, world, **{"version:missing": "true"}) == {"c"}


async def test_url(client, world):
    assert await _keys(client, world, url=f"{URL}/surgery") == {"b"}
    assert await _keys(client, world, url=URL) == set()
    assert await _keys(client, world, **{"url:below": URL}) == ALL
    assert await _keys(client, world, **{"url:above": f"{URL}/surgery/v2"}) == {"b"}


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"title": "consultation"}, {"a"}),
        ({"title": "zoe"}, set()),
        ({"title:contains": "zoe"}, {"a"}),
        ({"title:exact": "Surgery tariff"}, {"b"}),
        ({"publisher": "example"}, {"a"}),
        ({"description:contains": "pricing"}, {"a", "b"}),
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


async def test_identifier_jurisdiction_context(client, world):
    assert await _keys(client, world, identifier="CID-A") == {"a"}
    assert await _keys(client, world, identifier=f"{DEFINITION_IDS}|") == {"a"}
    assert await _keys(client, world, jurisdiction="IN") == {"a"}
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


async def test_unsearched_elements_are_unknown_parameters(client, world):
    assert await _keys(client, world, code="CONS") == ALL  # ignored: R4 defines none
    strict = await client.get(
        BASE + "/", params={"code": "CONS"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400


async def test_revinclude_provenance(client, world):
    organization = await create_organization(client)
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"ChargeItemDefinition/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Organization/{organization}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    included = {
        e["resource"]["resourceType"]
        for e in bundle["entry"]
        if e["search"]["mode"] == "include"
    }
    assert included == {"Provenance"}


# -- result parameters and handling ---------------------------------------------------------


async def test_sort_count_and_handling(client, world):
    bundle = await _search(client, {"_sort": "date", "date:missing": "false"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["b"], world["a"]]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, status="active", version="2.0") == set()
    assert await _status(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"status": "draft"})
    assert post.json()["total"] == 1
