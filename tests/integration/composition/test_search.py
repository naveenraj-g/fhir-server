"""FHIR R4 search over Composition (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/composition.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.composition.support import (
    API,
    BASE,
    DOC_IDS,
    LOINC,
    composition_body,
    concept,
    create_composition,
    create_encounter,
    create_organization,
    create_patient,
    create_practitioner,
    encounter_body,
)

ALL = {"a", "b", "c"}
CONF = "http://terminology.hl7.org/CodeSystem/v3-Confidentiality"
SCT = "http://snomed.info/sct"


@pytest.fixture
async def world(client):
    """c  a minimal consultation note ("Progress note", preliminary, 2025-12-01)
    a  final discharge summary of patient p1 in an encounter: identifier DOC-A, category,
       confidentiality N, authored and attested by the practitioner, an event in January 2026, a
       section with an observation entry and a nested section; replaces c (by reference)
    b  amended document of patient p2 by the organization, confidentiality R, relating to
       another document by identifier, event open ended from 2026-03-01
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["pr"] = await create_practitioner(client)
    w["org"] = await create_organization(client, name="Composition Org")
    w["enc"] = await create_encounter(
        client, encounter_body(subject={"reference": f"Patient/{w['p1']}"})
    )
    observation = await client.post(
        f"{API}/observations/", json={"status": "final", "code": {"text": "rate"}}
    )
    assert observation.status_code == 201, observation.text
    w["obs"] = int(observation.json()["id"])
    w["c"] = await create_composition(
        client,
        composition_body(
            status="preliminary",
            type=concept(LOINC, "11506-3", "Progress note"),
            date="2025-12-01",
            title="Progress note",
        ),
    )
    practitioner = {"reference": f"Practitioner/{w['pr']}"}
    w["a"] = await create_composition(
        client,
        composition_body(
            identifier={"system": DOC_IDS, "value": "DOC-A"},
            category=[concept(LOINC, "11503-0")],
            subject={"reference": f"Patient/{w['p1']}"},
            encounter={"reference": f"Encounter/{w['enc']}"},
            author=[practitioner],
            title="Discharge summary of Zoë",
            confidentiality="N",
            attester=[{"mode": "legal", "party": practitioner}],
            relatesTo=[
                {
                    "code": "replaces",
                    "targetReference": {"reference": f"Composition/{w['c']}"},
                }
            ],
            event=[
                {
                    "code": [concept(SCT, "11429006")],
                    "period": {"start": "2026-01-10", "end": "2026-01-15"},
                }
            ],
            section=[
                {
                    "title": "Results",
                    "code": concept(LOINC, "30954-2"),
                    "entry": [{"reference": f"Observation/{w['obs']}"}],
                    "section": [
                        {
                            "code": concept(LOINC, "99999-9"),
                            "entry": [{"reference": f"Organization/{w['org']}"}],
                        }
                    ],
                }
            ],
        ),
    )
    w["b"] = await create_composition(
        client,
        composition_body(
            status="amended",
            subject={"reference": f"Patient/{w['p2']}"},
            date="2026-03-05",
            author=[{"reference": f"Organization/{w['org']}"}],
            title="Referral",
            confidentiality="R",
            relatesTo=[
                {
                    "code": "appends",
                    "targetIdentifier": {"system": DOC_IDS, "value": "OLD-1"},
                }
            ],
            event=[{"period": {"start": "2026-03-01"}}],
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


async def _status(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).status_code


# -- codes, strings, dates ------------------------------------------------------------------


async def test_status_and_confidentiality(client, world):
    assert await _keys(client, world, status="final") == {"a"}
    system = "http://hl7.org/fhir/composition-status"
    assert await _keys(client, world, status=f"{system}|amended") == {"b"}
    assert await _keys(client, world, status="|final") == set()
    assert await _keys(client, world, status="broken") == set()
    assert await _keys(client, world, **{"status:not": "final"}) == {"b", "c"}
    assert await _keys(client, world, confidentiality="R") == {"b"}
    assert await _keys(client, world, confidentiality=f"{CONF}|N") == {"a"}
    assert await _keys(client, world, confidentiality="urn:x|N") == set()
    assert await _keys(client, world, **{"confidentiality:missing": "true"}) == {"c"}


async def test_date_and_title(client, world):
    assert await _keys(client, world, date="2026-01-15") == {"a"}
    assert await _keys(client, world, date="lt2026") == {"c"}
    assert await _keys(client, world, date="ge2026-03-01") == {"b"}
    assert await _keys(client, world, title="discharge") == {"a"}
    assert await _keys(client, world, title="summary") == set()  # starts-with
    assert await _keys(client, world, **{"title:contains": "zoe"}) == {"a"}
    assert await _keys(client, world, **{"title:exact": "Referral"}) == {"b"}


async def test_event_period_and_context(client, world):
    assert await _keys(client, world, period="2026-01") == {"a"}
    assert await _keys(client, world, period="gt2026-06-01") == {"b"}  # open ended
    assert await _keys(client, world, **{"period:missing": "true"}) == {"c"}
    assert await _keys(client, world, context=f"{SCT}|11429006") == {"a"}


# -- tokens ---------------------------------------------------------------------------------


async def test_type_category_section(client, world):
    assert await _keys(client, world, type="11506-3") == {"c"}
    assert await _keys(client, world, **{"type:text": "discharge"}) == {"a", "b"}
    assert await _keys(client, world, category=f"{LOINC}|11503-0") == {"a"}
    assert await _keys(client, world, section="30954-2") == {"a"}
    # R4's expression reads the top-level section only
    assert await _keys(client, world, section="99999-9") == set()


async def test_identifiers(client, world):
    assert await _keys(client, world, identifier="DOC-A") == {"a"}
    assert await _keys(client, world, identifier=f"{DOC_IDS}|") == {"a"}
    assert await _keys(client, world, **{"related-id": "OLD-1"}) == {"b"}
    assert await _keys(client, world, **{"related-id": f"{DOC_IDS}|OLD-1"}) == {"b"}
    assert await _keys(client, world, **{"related-id:missing": "true"}) == {"a", "c"}


# -- references -----------------------------------------------------------------------------


async def test_subject_and_patient(client, world):
    p1 = f"Patient/{world['p1']}"
    assert await _keys(client, world, subject=p1) == {"a"}
    assert await _status(client, subject=str(world["p1"])) == 400  # ambiguous
    assert await _keys(client, world, patient=str(world["p2"])) == {"b"}
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"c"}


async def test_encounter_author_attester(client, world):
    encounter = f"Encounter/{world['enc']}"
    assert await _keys(client, world, encounter=encounter) == {"a"}
    practitioner = f"Practitioner/{world['pr']}"
    assert await _keys(client, world, author=practitioner) == {"a"}
    assert await _keys(client, world, author=f"Organization/{world['org']}") == {"b"}
    assert await _keys(client, world, attester=practitioner) == {"a"}
    assert await _keys(client, world, **{"attester:missing": "true"}) == {"b", "c"}
    assert await _status(client, **{"attester:Device": "1"}) == 400


async def test_entry_and_related_ref(client, world):
    assert await _keys(client, world, entry=f"Observation/{world['obs']}") == {"a"}
    # a nested section's entry is not searched (R4: Composition.section.entry)
    assert await _keys(client, world, entry=f"Organization/{world['org']}") == set()
    related = {"related-ref": str(world["c"])}
    assert await _keys(client, world, **related) == {"a"}


async def test_chaining(client, world):
    assert await _keys(client, world, **{"patient._id": str(world["p2"])}) == {"b"}
    assert await _keys(client, world, **{"author:Organization.name": "Compo"}) == {"b"}
    assert await _keys(client, world, **{"entry:Observation.code:text": "rate"}) == {
        "a"
    }
    assert await _keys(client, world, **{"related-ref.title": "Progress"}) == {"a"}


@pytest.mark.parametrize(
    ("include", "rtype", "key"),
    [
        ("Composition:patient", "Patient", "p1"),
        ("Composition:encounter", "Encounter", "enc"),
        ("Composition:author", "Practitioner", "pr"),
        ("Composition:attester", "Practitioner", "pr"),
        ("Composition:entry", "Observation", "obs"),
        ("Composition:related-ref", "Composition", "c"),
    ],
)
async def test_include(client, world, include, rtype, key):
    bundle = await _search(client, {"_id": str(world["a"]), "_include": include})
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param"),
    [
        ("patients", "p1", "Composition:patient"),
        ("patients", "p1", "Composition:subject"),
        ("encounters", "enc", "Composition:encounter"),
        ("practitioners", "pr", "Composition:author"),
        ("practitioners", "pr", "Composition:attester"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param):
    resp = await client.get(
        f"{API}/{route}/", params={"_id": str(world[key]), "_revinclude": param}
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Composition", "include") == {world["a"]}


async def test_revinclude_related_and_provenance(client, world):
    related = await _search(
        client, {"_id": str(world["c"]), "_revinclude": "Composition:related-ref"}
    )
    assert _of_type(related, "Composition", "include") == {world["a"]}
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Composition/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Practitioner/{world['pr']}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


# -- result parameters and handling ---------------------------------------------------------


async def test_sort_count_and_handling(client, world):
    bundle = await _search(client, {"_sort": "date"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["c"], world["a"], world["b"]]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, status="final", confidentiality="R") == set()
    assert await _keys(client, world, colour="red") == ALL
    strict = await client.get(
        BASE + "/", params={"colour": "red"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400
    assert await _status(client, **{"status:exact": "final"}) == 400
    post = await client.post(BASE + "/_search", data={"status": "final"})
    assert post.json()["total"] == 1
