"""FHIR search over ChargeItemDefinition, served in R5 (https://hl7.org/fhir/R5/search.html,
https://hl7.org/fhir/R5/chargeitemdefinition.html#search).

One block per search parameter - R5's, then `instance`, the one this server adds - then the
composites, `_include` / `_revinclude`, result parameters and handling.
"""

import pytest

from tests.integration.charge_item_definition.support import (
    API,
    BASE,
    DEFINITION_IDS,
    INSTANCE_ROUTES,
    URL,
    concept,
    create_definition,
    create_instance,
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
    a  active "Consultation tariff of Zoë" 1.0 in India, dated 2026-01-15, in use during 2026
       and again during 2028 (two applicability entries), identifier CID-A; use contexts:
       focus = opd, and age = 18 years or more; instance: a HealthcareService and a Medication
    b  retired "Surgery tariff" 2.0, dated 2025-06-01, open ended from 2025-07-01; use contexts:
       focus = surgery, and age = 5 years; instance: a PlanDefinition and a Device known only by
       its identifier
    """
    w = {
        "healthcare_service": await create_instance(client, "HealthcareService"),
        "medication": await create_instance(client, "Medication"),
        "plan_definition": await create_instance(client, "PlanDefinition"),
    }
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
            applicability=[
                {"effectivePeriod": {"start": "2026-01-01", "end": "2026-12-31"}},
                {"effectivePeriod": {"start": "2028-01-01", "end": "2028-12-31"}},
            ],
            instance=[
                {"reference": f"HealthcareService/{w['healthcare_service']}"},
                {"reference": f"Medication/{w['medication']}"},
            ],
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
            applicability=[{"effectivePeriod": {"start": "2025-07-01"}}],
            instance=[
                {"reference": f"PlanDefinition/{w['plan_definition']}"},
                {
                    "type": "Device",
                    "identifier": {"system": "urn:i", "value": "dev-7"},
                },
            ],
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
    assert await _keys(client, world, **{"date:missing": "true"}) == {"c"}


async def test_effective_reads_every_applicability_period(client, world):
    # R5: `applicability.effectivePeriod`, one period per applicability entry
    assert await _keys(client, world, effective="gt2027") == {
        "a",
        "b",
    }  # 2028; open ended
    assert await _keys(client, world, effective="2026") == {"a"}
    assert await _keys(client, world, effective="2028") == {"a"}  # the second entry
    assert await _keys(client, world, effective="2027") == set()  # between the two
    assert await _keys(client, world, effective="lt2025-07-01") == set()
    assert await _keys(client, world, **{"effective:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"effective:missing": "false"}) == {"a", "b"}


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
    for name in ("code", "name", "derivedFromUri", "effectivePeriod"):
        # ignored: R5 defines no search parameter for it
        assert await _keys(client, world, **{name: "x"}) == ALL, name
        strict = await client.get(
            BASE + "/", params={name: "x"}, headers={"Prefer": "handling=strict"}
        )
        assert strict.status_code == 400, name


# -- instance (server-defined) --------------------------------------------------------------


async def test_instance_by_reference(client, world):
    hs, med, plan = (
        world["healthcare_service"],
        world["medication"],
        world["plan_definition"],
    )
    assert await _keys(client, world, instance=f"HealthcareService/{hs}") == {"a"}
    assert await _keys(client, world, instance=f"Medication/{med}") == {"a"}
    assert await _keys(client, world, instance=f"PlanDefinition/{plan}") == {"b"}
    assert (
        await _keys(client, world, instance=f"Medication/{plan}") == set()
    )  # type counts
    assert await _keys(client, world, **{"instance:HealthcareService": str(hs)}) == {
        "a"
    }
    assert await _keys(
        client, world, instance=f"HealthcareService/{hs},PlanDefinition/{plan}"
    ) == {"a", "b"}


async def test_instance_needs_a_type_and_only_takes_its_targets(client, world):
    hs = world["healthcare_service"]
    assert await _status(client, instance=str(hs)) == 400  # a bare id is ambiguous
    assert await _status(client, **{"instance:Patient": "1"}) == 400  # not a target
    # a full reference of another type simply matches nothing
    assert await _keys(client, world, instance="Patient/1") == set()


async def test_instance_missing_and_identifier(client, world):
    assert await _keys(client, world, **{"instance:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"instance:missing": "false"}) == {"a", "b"}
    assert await _keys(client, world, **{"instance:identifier": "urn:i|dev-7"}) == {"b"}
    assert await _keys(client, world, **{"instance:identifier": "urn:i|other"}) == set()


async def test_instance_chains_through_the_instances(client, world):
    assert await _keys(
        client, world, **{"instance:HealthcareService.name": "outpatient"}
    ) == {"a"}
    assert (
        await _keys(client, world, **{"instance:HealthcareService.name": "surgery"})
        == set()
    )
    assert await _keys(
        client, world, **{"instance:PlanDefinition.status": "active"}
    ) == {"b"}
    assert await _status(client, **{"instance:DeviceDefinition.type": "x"}) == 200
    # a type that is not a target of `instance` cannot be chained through
    assert await _status(client, **{"instance:Patient.name": "x"}) == 400


async def test_include_instance(client, world):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": "ChargeItemDefinition:instance"}
    )
    included = {
        (e["resource"]["resourceType"], int(e["resource"]["id"]))
        for e in bundle["entry"]
        if e["search"]["mode"] == "include"
    }
    assert included == {
        ("HealthcareService", world["healthcare_service"]),
        ("Medication", world["medication"]),
    }
    narrowed = await _search(
        client,
        {
            "_id": str(world["a"]),
            "_include": "ChargeItemDefinition:instance:HealthcareService",
        },
    )
    assert {
        e["resource"]["resourceType"]
        for e in narrowed["entry"]
        if e["search"]["mode"] == "include"
    } == {"HealthcareService"}


@pytest.mark.parametrize("resource_type", sorted(INSTANCE_ROUTES))
async def test_revinclude_from_every_instance_type(client, resource_type):
    """`GET /<type>?_revinclude=ChargeItemDefinition:instance` brings in the definitions that
    name the matched resource - declared on all six resources an instance can be."""
    row = await create_instance(client, resource_type)
    definition = await create_definition(
        client, definition_body(instance=[{"reference": f"{resource_type}/{row}"}])
    )
    await create_definition(client, definition_body(url=f"{URL}/unrelated"))
    route = INSTANCE_ROUTES[resource_type][0]
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(row), "_revinclude": "ChargeItemDefinition:instance"},
    )
    assert resp.status_code == 200, resp.text
    included = [
        (e["resource"]["resourceType"], int(e["resource"]["id"]))
        for e in resp.json()["entry"]
        if e["search"]["mode"] == "include"
    ]
    assert included == [("ChargeItemDefinition", definition)]


async def test_instance_sort_and_other_definitions_are_untouched(client, world):
    bundle = await _search(client, {"instance:missing": "false", "_sort": "instance"})
    assert {int(e["resource"]["id"]) for e in bundle["entry"]} == {
        world["a"],
        world["b"],
    }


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
