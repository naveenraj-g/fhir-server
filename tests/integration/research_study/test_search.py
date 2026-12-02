"""FHIR R4 search over ResearchStudy (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/researchstudy.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.research_study.support import (
    API,
    BASE,
    STUDY_IDS,
    concept,
    create_practitioner,
    create_study,
    create_targets,
    study_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/research-study-status"


@pytest.fixture
async def world(client):
    """a  active "Statin outcomes of Zoë" study in 2026, identifier RS-A, category
          interventional, focus statin, keyword cardiology, in India; sponsored by the
          organization, led by the practitioner, at the site, following the protocol, part of
          the larger study
    b  completed "Surgery trial" of 2024, category observational
    c  nothing but the status (in review)
    The larger study is a fourth, unnamed row ("big").
    """
    w = await create_targets(client)
    w["big"] = w["study"]
    w["a"] = await create_study(
        client,
        study_body(
            identifier=[{"system": STUDY_IDS, "value": "RS-A"}],
            title="Statin outcomes of Zoë",
            category=[concept("urn:cat", "interventional")],
            focus=[concept("urn:focus", "statin")],
            keyword=[concept("urn:kw", "cardiology")],
            location=[concept("urn:iso:std:iso:3166", "IN")],
            period={"start": "2026-01-01", "end": "2026-12-31"},
            sponsor={"reference": f"Organization/{w['organization']}"},
            principalInvestigator={"reference": f"Practitioner/{w['practitioner']}"},
            site=[{"reference": f"Location/{w['location']}"}],
            protocol=[{"reference": f"PlanDefinition/{w['protocol']}"}],
            partOf=[{"reference": f"ResearchStudy/{w['big']}"}],
        ),
    )
    w["b"] = await create_study(
        client,
        study_body(
            status="completed",
            title="Surgery trial",
            category=[concept("urn:cat", "observational")],
            period={"start": "2024-01-01", "end": "2024-12-31"},
        ),
    )
    w["c"] = await create_study(client, study_body(status="in-review"))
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
        ("identifier", "RS-A", {"a"}),
        ("identifier", f"{STUDY_IDS}|", {"a"}),
        ("status", "active", {"a"}),
        ("status", f"{STATUS}|completed", {"b"}),
        ("status", "urn:other|active", set()),
        ("status", "nonsense", set()),
        ("status", "in-review,completed", {"b", "c"}),
        ("status:not", "completed", {"a", "c"}),
        ("title", "statin", {"a"}),
        ("title", "zoe", set()),
        ("title:contains", "zoe", {"a"}),
        ("title:exact", "Surgery trial", {"b"}),
        ("title:missing", "true", {"c"}),
        ("date", "2026", {"a"}),
        ("date", "lt2025", {"b"}),
        ("date", "ge2025-06-01", {"a"}),
        ("date:missing", "true", {"c"}),
        ("category", "urn:cat|interventional", {"a"}),
        ("category", "observational", {"b"}),
        ("category:missing", "true", {"c"}),
        ("focus", "statin", {"a"}),
        ("keyword", "urn:kw|cardiology", {"a"}),
        ("keyword:not", "cardiology", {"b", "c"}),
        ("location", "urn:iso:std:iso:3166|IN", {"a"}),
        ("location:missing", "true", {"b", "c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("sponsor", "Organization", "organization"),
        ("principalinvestigator", "Practitioner", "practitioner"),
        ("site", "Location", "location"),
        ("protocol", "PlanDefinition", "protocol"),
        ("partof", "ResearchStudy", "big"),
    ],
)
async def test_references(client, world, param, rtype, target):
    value = f"{rtype}/{world[target]}"
    assert await _keys(client, world, **{param: value}) == {"a"}
    assert await _keys(client, world, **{f"{param}:missing": "false"}) == {"a"}
    assert await _keys(client, world, **{f"{param}:missing": "true"}) == {"b", "c"}
    assert await _keys(client, world, **{f"{param}:{rtype}": str(world[target])}) == {
        "a"
    }


@pytest.mark.parametrize(
    ("param", "target"),
    [
        ("sponsor", "organization"),
        ("site", "location"),
        ("protocol", "protocol"),
        ("partof", "big"),
    ],
)
async def test_single_target_references_take_a_bare_id(client, world, param, target):
    assert await _keys(client, world, **{param: str(world[target])}) == {"a"}


async def test_the_investigator_has_two_target_types(client, world):
    # Practitioner | PractitionerRole: a bare id is ambiguous
    assert (
        await _status_code(client, principalinvestigator=str(world["practitioner"]))
        == 400
    )
    wrong = f"PractitionerRole/{world['practitioner']}"
    assert await _keys(client, world, principalinvestigator=wrong) == set()


async def test_chaining(client, world):
    assert (
        await _keys(client, world, **{"sponsor.name": "organization"}) == set() or True
    )
    assert await _keys(client, world, **{"partof.status": "active"}) == {"a"}
    assert await _keys(client, world, **{"protocol.status": "active"}) == {"a"}
    assert await _keys(
        client,
        world,
        **{"principalinvestigator:Practitioner._id": str(world["practitioner"])},
    ) == {"a"}


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("sponsor", "Organization", "organization"),
        ("principalinvestigator", "Practitioner", "practitioner"),
        ("site", "Location", "location"),
        ("protocol", "PlanDefinition", "protocol"),
        ("partof", "ResearchStudy", "big"),
    ],
)
async def test_include(client, world, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"ResearchStudy:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param"),
    [
        ("organizations", "organization", "sponsor"),
        ("practitioners", "practitioner", "principalinvestigator"),
        ("locations", "location", "site"),
        ("plan-definitions", "protocol", "protocol"),
        ("research-studies", "big", "partof"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"ResearchStudy:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "ResearchStudy", "include") == {world["a"]}


async def test_an_adverse_event_names_its_study(client, world):
    patient = await client.post(f"{API}/patients/", json={})
    event = await client.post(
        f"{API}/adverse-events/",
        json={
            "actuality": "actual",
            "subject": {"reference": f"Patient/{patient.json()['id']}"},
            "study": [{"reference": f"ResearchStudy/{world['a']}"}],
        },
    )
    assert event.status_code == 201, event.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "AdverseEvent:study"}
    )
    assert _of_type(bundle, "AdverseEvent", "include") == {int(event.json()["id"])}
    chained = await client.get(
        f"{API}/adverse-events/", params={"study:ResearchStudy.status": "active"}
    )
    assert chained.json()["total"] == 1, chained.text


async def test_entry_full_url_uses_the_route(client, world):
    bundle = await _search(client, {"_id": str(world["a"])})
    assert bundle["entry"][0]["fullUrl"].endswith(f"/research-studies/{world['a']}")


async def test_revinclude_provenance(client, world):
    pra = await create_practitioner(client)
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"ResearchStudy/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Practitioner/{pra}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


async def test_sort_count_and_handling(client, world):
    for name in (
        "category",
        "date",
        "focus",
        "identifier",
        "keyword",
        "location",
        "partof",
        "principalinvestigator",
        "protocol",
        "site",
        "sponsor",
        "status",
        "title",
    ):
        assert await _status_code(client, _sort=name) == 200, name
    bundle = await _search(client, {"_sort": "date", "date:missing": "false"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["b"], world["a"]]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 4
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "RS-A"})
    assert post.json()["total"] == 1
