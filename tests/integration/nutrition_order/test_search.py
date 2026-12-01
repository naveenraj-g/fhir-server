"""FHIR R4 search over NutritionOrder (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/nutritionorder.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.nutrition_order.support import (
    API,
    BASE,
    ORDER_IDS,
    care_plan_body,
    concept,
    create_care_plan,
    create_encounter,
    create_observation,
    create_order,
    create_patient,
    create_practitioner,
    create_report,
    encounter_body,
    observation_body,
    order_body,
    report_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/request-status"
PLAN = "https://fhir-server.dev/fhir/PlanDefinition/diet"
PROTOCOL = "https://fhir-server.dev/protocols/diet"


@pytest.fixture
async def world(client):
    """a  active oral diet for the patient in the encounter, ordered 2026-01-15 by the
          practitioner, identifier NO-A, with a canonical and a uri
    b  completed order of 2026-03-01 with two supplements and an enteral formula
    c  a bare draft
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["enc"] = await create_encounter(client, encounter_body())
    w["pra"] = await create_practitioner(client)
    w["a"] = await create_order(
        client,
        order_body(
            identifier=[{"system": ORDER_IDS, "value": "NO-A"}],
            patient={"reference": f"Patient/{w['pat']}"},
            encounter={"reference": f"Encounter/{w['enc']}"},
            orderer={"reference": f"Practitioner/{w['pra']}"},
            instantiatesCanonical=[f"{PLAN}|1.0"],
            instantiatesUri=[PROTOCOL],
            oralDiet={"type": [concept("urn:diet", "low-sodium", "Low sodium diet")]},
        ),
    )
    w["b"] = await create_order(
        client,
        order_body(
            status="completed",
            dateTime="2026-03-01",
            supplement=[
                {"type": concept("urn:supplement", "protein")},
                {"type": concept("urn:supplement", "fibre")},
            ],
            enteralFormula={
                "baseFormulaType": concept("urn:formula", "standard"),
                "additiveType": concept("urn:additive", "lipid"),
            },
        ),
    )
    w["c"] = await create_order(
        client, order_body(status="draft", dateTime="2025-06-01")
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


@pytest.mark.parametrize(
    ("param", "value", "expected"),
    [
        ("identifier", "NO-A", {"a"}),
        ("identifier", f"{ORDER_IDS}|", {"a"}),
        ("status", "active", {"a"}),
        ("status", f"{STATUS}|completed", {"b"}),
        ("status", "urn:other|active", set()),
        ("status", "nonsense", set()),
        ("status:not", "active", {"b", "c"}),
        ("datetime", "2026-01-15", {"a"}),
        ("datetime", "ge2026-02-01", {"b"}),
        ("datetime", "lt2026", {"c"}),
        ("oraldiet", "urn:diet|low-sodium", {"a"}),
        ("oraldiet:text", "low sodium", {"a"}),
        ("oraldiet:missing", "true", {"b", "c"}),
        ("supplement", "protein", {"b"}),
        ("supplement", "fibre", {"b"}),
        ("formula", "urn:formula|standard", {"b"}),
        ("formula", "lipid", set()),
        ("additive", "lipid", {"b"}),
        ("instantiates-canonical", PLAN, {"a"}),
        ("instantiates-canonical", f"{PLAN}|2.0", set()),
        ("instantiates-uri", PROTOCOL, {"a"}),
        ("instantiates-uri:below", "https://fhir-server.dev/protocols", {"a"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


async def test_references(client, world):
    assert await _keys(client, world, patient=str(world["pat"])) == {"a"}
    assert await _keys(client, world, patient=f"Patient/{world['pat']}") == {"a"}
    assert await _keys(client, world, encounter=str(world["enc"])) == {"a"}
    assert await _keys(client, world, provider=f"Practitioner/{world['pra']}") == {"a"}
    assert await _keys(client, world, **{"provider:missing": "true"}) == {"b", "c"}
    # two target types, so a bare id is ambiguous
    assert await _status_code(client, provider=str(world["pra"])) == 400


async def test_chaining(client, world):
    assert await _keys(client, world, **{"encounter.status": "in-progress"}) == {"a"}
    assert await _keys(client, world, **{"patient._id": str(world["pat"])}) == {"a"}
    assert await _keys(
        client, world, **{"provider:Practitioner._id": str(world["pra"])}
    ) == {"a"}


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("patient", "Patient", "pat"),
        ("encounter", "Encounter", "enc"),
        ("provider", "Practitioner", "pra"),
    ],
)
async def test_include(client, world, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"NutritionOrder:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param"),
    [
        ("patients", "pat", "patient"),
        ("encounters", "enc", "encounter"),
        ("practitioners", "pra", "provider"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"NutritionOrder:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "NutritionOrder", "include") == {world["a"]}


async def test_resources_that_name_an_order(client, world):
    reference = {"reference": f"NutritionOrder/{world['a']}"}
    observation = await create_observation(
        client, observation_body(basedOn=[reference])
    )
    report = await create_report(client, report_body(basedOn=[reference]))
    plan = await create_care_plan(
        client, care_plan_body(activity=[{"reference": reference}])
    )
    for param, rtype, expected in (
        ("Observation:based-on", "Observation", observation),
        ("DiagnosticReport:based-on", "DiagnosticReport", report),
        ("CarePlan:activity-reference", "CarePlan", plan),
    ):
        bundle = await _search(client, {"_id": str(world["a"]), "_revinclude": param})
        assert _of_type(bundle, rtype, "include") == {expected}, param

    for route, rtype, record, param in (
        ("observations", "Observation", observation, "based-on"),
        ("diagnostic-reports", "DiagnosticReport", report, "based-on"),
        ("care-plans", "CarePlan", plan, "activity-reference"),
    ):
        chained = await client.get(
            f"{API}/{route}/",
            params={f"{param}:NutritionOrder.status": "active"},
        )
        assert chained.json()["total"] == 1, chained.text
        included = await client.get(
            f"{API}/{route}/",
            params={"_id": str(record), "_include": f"{rtype}:{param}"},
        )
        assert _of_type(included.json(), "NutritionOrder", "include") == {world["a"]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"NutritionOrder/{world['a']}"}],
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
    bundle = await _search(client, {"_sort": "-datetime"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["b"], world["a"], world["c"]]
    for name in ("status", "identifier", "oraldiet", "supplement", "instantiates-uri"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "NO-A"})
    assert post.json()["total"] == 1
