"""FHIR R4 search over ResearchSubject (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/researchsubject.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.research_subject.support import (
    API,
    BASE,
    SUBJECT_IDS,
    create_patient,
    create_practitioner,
    create_study,
    create_subject,
    study_body,
    subject_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/research-subject-status"


@pytest.fixture
async def world(client):
    """a  on-study participation of the patient in the study during 2026, identifier SUBJ-A
    b  withdrawn participation of 2024, with absolute (external) study and patient
    c  a screening subject with no period
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["study"] = await create_study(client, study_body(title="Statin outcomes"))
    w["a"] = await create_subject(
        client,
        subject_body(
            identifier=[{"system": SUBJECT_IDS, "value": "SUBJ-A"}],
            period={"start": "2026-01-01", "end": "2026-12-31"},
            study={"reference": f"ResearchStudy/{w['study']}"},
            individual={"reference": f"Patient/{w['pat']}"},
        ),
    )
    w["b"] = await create_subject(
        client,
        subject_body(
            status="withdrawn", period={"start": "2024-01-01", "end": "2024-12-31"}
        ),
    )
    w["c"] = await create_subject(client, subject_body(status="screening"))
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
        ("identifier", "SUBJ-A", {"a"}),
        ("identifier", f"{SUBJECT_IDS}|", {"a"}),
        ("identifier:missing", "true", {"b", "c"}),
        ("status", "on-study", {"a"}),
        ("status", f"{STATUS}|withdrawn", {"b"}),
        ("status", "urn:other|on-study", set()),
        ("status", "nonsense", set()),
        ("status", "screening,withdrawn", {"b", "c"}),
        ("status:not", "on-study", {"b", "c"}),
        ("date", "2026", {"a"}),
        ("date", "lt2025", {"b"}),
        ("date", "ge2025-06-01", {"a"}),
        ("date:missing", "true", {"c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("study", "ResearchStudy", "study"),
        ("individual", "Patient", "pat"),
        ("patient", "Patient", "pat"),
    ],
)
async def test_references(client, world, param, rtype, target):
    # one target type each, so a bare id works
    assert await _keys(client, world, **{param: str(world[target])}) == {"a"}
    assert await _keys(client, world, **{param: f"{rtype}/{world[target]}"}) == {"a"}
    # required elements: every subject has one (b and c an external one)
    assert await _keys(client, world, **{f"{param}:missing": "true"}) == set()
    assert await _keys(client, world, **{f"{param}:missing": "false"}) == ALL
    chained = {f"{param}._id": str(world[target])}
    assert await _keys(client, world, **chained) == {"a"}


async def test_chaining_through_the_study(client, world):
    assert await _keys(client, world, **{"study.title": "statin"}) == {"a"}
    assert await _keys(client, world, **{"study.status": "active"}) == {"a"}
    assert await _keys(client, world, **{"study.status": "completed"}) == set()


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("study", "ResearchStudy", "study"),
        ("individual", "Patient", "pat"),
        ("patient", "Patient", "pat"),
    ],
)
async def test_include(client, world, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"ResearchSubject:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param"),
    [
        ("patients", "pat", "individual"),
        ("patients", "pat", "patient"),
        ("research-studies", "study", "study"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"ResearchSubject:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "ResearchSubject", "include") == {world["a"]}


async def test_entry_full_url_uses_the_route(client, world):
    bundle = await _search(client, {"_id": str(world["a"])})
    assert bundle["entry"][0]["fullUrl"].endswith(f"/research-subjects/{world['a']}")


async def test_revinclude_provenance(client, world):
    pra = await create_practitioner(client)
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"ResearchSubject/{world['a']}"}],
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
    for name in ("date", "identifier", "individual", "patient", "status", "study"):
        assert await _status_code(client, _sort=name) == 200, name
    bundle = await _search(client, {"_sort": "date", "date:missing": "false"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["b"], world["a"]]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "on-study"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "SUBJ-A"})
    assert post.json()["total"] == 1
