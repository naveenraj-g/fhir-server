"""FHIR R4 search over VisionPrescription (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/visionprescription.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.vision_prescription.support import (
    API,
    BASE,
    PRESCRIPTION_IDS,
    care_plan_body,
    create_care_plan,
    create_encounter,
    create_patient,
    create_practitioner,
    create_prescription,
    encounter_body,
    prescription_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/fm-status"


@pytest.fixture
async def world(client):
    """a  active prescription of 2026-01-15 for the patient in the encounter, written by the
          practitioner, identifier VP-A
    b  cancelled prescription of 2026-03-01
    c  draft of 2025-06-01
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["enc"] = await create_encounter(client, encounter_body())
    w["pra"] = await create_practitioner(client)
    w["a"] = await create_prescription(
        client,
        prescription_body(
            identifier=[{"system": PRESCRIPTION_IDS, "value": "VP-A"}],
            patient={"reference": f"Patient/{w['pat']}"},
            encounter={"reference": f"Encounter/{w['enc']}"},
            prescriber={"reference": f"Practitioner/{w['pra']}"},
        ),
    )
    w["b"] = await create_prescription(
        client, prescription_body(status="cancelled", dateWritten="2026-03-01")
    )
    w["c"] = await create_prescription(
        client, prescription_body(status="draft", dateWritten="2025-06-01")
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
        ("identifier", "VP-A", {"a"}),
        ("identifier", f"{PRESCRIPTION_IDS}|", {"a"}),
        ("identifier:missing", "true", {"b", "c"}),
        ("status", "active", {"a"}),
        ("status", f"{STATUS}|cancelled", {"b"}),
        ("status", "urn:other|active", set()),
        ("status", "nonsense", set()),
        ("status:not", "active", {"b", "c"}),
        ("datewritten", "2026-01-15", {"a"}),
        ("datewritten", "ge2026-02-01", {"b"}),
        ("datewritten", "lt2026", {"c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


async def test_references(client, world):
    assert await _keys(client, world, patient=str(world["pat"])) == {"a"}
    assert await _keys(client, world, patient=f"Patient/{world['pat']}") == {"a"}
    assert await _keys(client, world, encounter=str(world["enc"])) == {"a"}
    prescriber = f"Practitioner/{world['pra']}"
    assert await _keys(client, world, prescriber=prescriber) == {"a"}
    assert await _keys(client, world, **{"encounter:missing": "true"}) == {"b", "c"}
    # two target types, so a bare id is ambiguous
    assert await _status_code(client, prescriber=str(world["pra"])) == 400


async def test_chaining(client, world):
    assert await _keys(client, world, **{"encounter.status": "in-progress"}) == {"a"}
    assert await _keys(client, world, **{"patient._id": str(world["pat"])}) == {"a"}
    assert await _keys(
        client, world, **{"prescriber:Practitioner._id": str(world["pra"])}
    ) == {"a"}


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("patient", "Patient", "pat"),
        ("encounter", "Encounter", "enc"),
        ("prescriber", "Practitioner", "pra"),
    ],
)
async def test_include(client, world, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"VisionPrescription:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param"),
    [
        ("patients", "pat", "patient"),
        ("encounters", "enc", "encounter"),
        ("practitioners", "pra", "prescriber"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param):
    resp = await client.get(
        f"{API}/{route}/",
        params={
            "_id": str(world[key]),
            "_revinclude": f"VisionPrescription:{param}",
        },
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "VisionPrescription", "include") == {world["a"]}


async def test_care_plan_activity_names_a_prescription(client, world):
    reference = {"reference": f"VisionPrescription/{world['a']}"}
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
        params={"activity-reference:VisionPrescription.status": "active"},
    )
    assert chained.json()["total"] == 1, chained.text
    included = await client.get(
        f"{API}/care-plans/",
        params={"_id": str(plan), "_include": "CarePlan:activity-reference"},
    )
    assert _of_type(included.json(), "VisionPrescription", "include") == {world["a"]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"VisionPrescription/{world['a']}"}],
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
    bundle = await _search(client, {"_sort": "-datewritten"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["b"], world["a"], world["c"]]
    for name in ("status", "identifier", "patient", "prescriber", "encounter"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "VP-A"})
    assert post.json()["total"] == 1
