"""FHIR R4 search over AdverseEvent (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/adverseevent.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.adverse_event.support import (
    API,
    BASE,
    concept,
    condition_body,
    create_condition,
    create_event,
    create_location,
    create_medication,
    create_patient,
    create_practitioner,
    create_study,
    create_substance,
    event_body,
    medication_body,
    study_body,
    substance_body,
)

ALL = {"a", "b", "c"}
ACTUALITY = "http://hl7.org/fhir/adverse-event-actuality"


@pytest.fixture
async def world(client):
    """a  actual event of 2026-01-15 for the patient, at the location, recorded by the
          practitioner, with every token, a resulting condition, a suspected medication and
          a study
    b  potential event of 2026-03-01 whose subject is the practitioner, with two suspects:
          a substance and a logical reference
    c  a bare event
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["pra"] = await create_practitioner(client)
    w["loc"] = await create_location(client)
    w["con"] = await create_condition(client, condition_body(w["pat"]))
    w["med"] = await create_medication(client, medication_body())
    w["sub"] = await create_substance(client, substance_body())
    w["study"] = await create_study(client, study_body())
    w["a"] = await create_event(
        client,
        event_body(
            subject={"reference": f"Patient/{w['pat']}"},
            date="2026-01-15",
            category=[concept("urn:cat", "use-error", "Product use error")],
            event=concept("urn:event", "rash"),
            seriousness=concept("urn:serious", "serious"),
            severity=concept("urn:severity", "severe"),
            location={"reference": f"Location/{w['loc']}"},
            recorder={"reference": f"Practitioner/{w['pra']}"},
            resultingCondition=[{"reference": f"Condition/{w['con']}"}],
            suspectEntity=[{"instance": {"reference": f"Medication/{w['med']}"}}],
            study=[{"reference": f"ResearchStudy/{w['study']}"}],
        ),
    )
    w["b"] = await create_event(
        client,
        event_body(
            actuality="potential",
            date="2026-03-01",
            subject={"reference": f"Practitioner/{w['pra']}"},
            category=[concept("urn:cat", "quality"), concept("urn:cat", "device")],
            suspectEntity=[
                {"instance": {"reference": f"Substance/{w['sub']}"}},
                {"instance": {"identifier": {"system": "urn:s", "value": "S-9"}}},
            ],
        ),
    )
    w["c"] = await create_event(client, event_body())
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
        ("actuality", "actual", {"a", "c"}),
        ("actuality", f"{ACTUALITY}|potential", {"b"}),
        ("actuality", "urn:other|actual", set()),
        ("actuality", "nonsense", set()),
        ("actuality:not", "actual", {"b"}),
        ("date", "2026-01-15", {"a"}),
        ("date", "ge2026-02-01", {"b"}),
        ("date:missing", "true", {"c"}),
        ("category", "urn:cat|use-error", {"a"}),
        ("category", "device", {"b"}),
        ("category:text", "product use", {"a"}),
        ("event", "urn:event|rash", {"a"}),
        ("seriousness", "serious", {"a"}),
        ("severity", "urn:severity|severe", {"a"}),
        ("severity:missing", "true", {"b", "c"}),
        ("substance:identifier", "urn:s|S-9", {"b"}),
        ("substance:missing", "true", {"c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


async def test_references(client, world):
    practitioner = f"Practitioner/{world['pra']}"
    assert await _keys(client, world, subject=f"Patient/{world['pat']}") == {"a"}
    assert await _keys(client, world, subject=practitioner) == {"b"}
    assert await _keys(client, world, recorder=practitioner) == {"a"}
    assert await _keys(client, world, location=str(world["loc"])) == {"a"}
    assert await _keys(client, world, resultingcondition=str(world["con"])) == {"a"}
    assert await _keys(client, world, substance=f"Medication/{world['med']}") == {"a"}
    assert await _keys(client, world, **{"substance:Substance": str(world["sub"])}) == {
        "b"
    }
    # several target types, so a bare id is ambiguous
    for name in ("subject", "recorder", "substance"):
        assert await _status_code(client, **{name: "1"}) == 400, name
    # R4 defines no `patient` or `identifier` parameter, so they are ignored
    assert await _keys(client, world, patient=str(world["pat"])) == ALL
    assert await _keys(client, world, identifier="AE-1") == ALL


async def test_chaining(client, world):
    for name, key, record in (
        ("subject:Patient", "pat", "a"),
        ("recorder:Practitioner", "pra", "a"),
        ("location", "loc", "a"),
        ("resultingcondition", "con", "a"),
        ("substance:Medication", "med", "a"),
        ("substance:Substance", "sub", "b"),
    ):
        found = await _keys(client, world, **{f"{name}._id": str(world[key])})
        assert found == {record}, name


@pytest.mark.parametrize(
    ("record", "param", "rtype", "target"),
    [
        ("a", "subject", "Patient", "pat"),
        ("a", "recorder", "Practitioner", "pra"),
        ("a", "location", "Location", "loc"),
        ("a", "resultingcondition", "Condition", "con"),
        ("a", "substance", "Medication", "med"),
        ("b", "substance", "Substance", "sub"),
    ],
)
async def test_include(client, world, record, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world[record]), "_include": f"AdverseEvent:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param", "found"),
    [
        ("patients", "pat", "subject", "a"),
        ("practitioners", "pra", "subject", "b"),
        ("practitioners", "pra", "recorder", "a"),
        ("locations", "loc", "location", "a"),
        ("conditions", "con", "resultingcondition", "a"),
        ("medication", "med", "substance", "a"),
        ("substances", "sub", "substance", "b"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, found):
    path = "medications" if route == "medication" else route
    resp = await client.get(
        f"{API}/{path}/",
        params={"_id": str(world[key]), "_revinclude": f"AdverseEvent:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "AdverseEvent", "include") == {world[found]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"AdverseEvent/{world['a']}"}],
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
    bundle = await _search(client, {"_sort": "-date"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids[:2] == [world["b"], world["a"]]
    for name in ("actuality", "category", "severity", "subject", "substance"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"actuality:exact": "actual"}) == 400
    post = await client.post(BASE + "/_search", data={"event": "rash"})
    assert post.json()["total"] == 1
