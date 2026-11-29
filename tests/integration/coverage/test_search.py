"""FHIR R4 search over Coverage (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/coverage.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.coverage.support import (
    API,
    BASE,
    CLASS,
    COVERAGE_IDS,
    concept,
    coverage_body,
    create_coverage,
    create_organization,
    create_patient,
    create_related_person,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/fm-status"


@pytest.fixture
async def world(client):
    """c  a minimal draft coverage: external beneficiary, display-only payor
    a  active coverage of patient p1, subscriber the related person, policy holder and payor the
       organization: identifier COV-A, type, class group CB135, dependent 01
    b  cancelled coverage of patient p2, who is also subscriber, policy holder and payor, with a
       logical payor and a plan class
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["rp"] = await create_related_person(client, w["p1"])
    w["org"] = await create_organization(client, name="Coverage Org")
    w["c"] = await create_coverage(client, coverage_body(status="draft"))
    organization = {"reference": f"Organization/{w['org']}"}
    w["a"] = await create_coverage(
        client,
        coverage_body(
            identifier=[{"system": COVERAGE_IDS, "value": "COV-A"}],
            type=concept("urn:t", "EHCPOL", "Extended healthcare"),
            policyHolder=organization,
            subscriber={"reference": f"RelatedPerson/{w['rp']}"},
            beneficiary={"reference": f"Patient/{w['p1']}"},
            dependent="01",
            payor=[organization],
            **{"class": [{"type": concept(CLASS, "group"), "value": "CB135 Zoë"}]},
        ),
    )
    p2 = {"reference": f"Patient/{w['p2']}"}
    w["b"] = await create_coverage(
        client,
        coverage_body(
            status="cancelled",
            policyHolder=p2,
            subscriber=p2,
            beneficiary=p2,
            payor=[p2, {"identifier": {"system": "urn:p", "value": "P-9"}}],
            **{"class": [{"type": concept(CLASS, "plan"), "value": "PL9"}]},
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


# -- codes, tokens, strings -----------------------------------------------------------------


async def test_status(client, world):
    assert await _keys(client, world, status="active") == {"a"}
    assert await _keys(client, world, status=f"{STATUS}|cancelled") == {"b"}
    assert await _keys(client, world, status="|active") == set()
    assert await _keys(client, world, status="broken") == set()
    assert await _keys(client, world, status="active,draft") == {"a", "c"}
    assert await _keys(client, world, **{"status:not": "active"}) == {"b", "c"}


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"type": "urn:t|EHCPOL"}, {"a"}),
        ({"type:text": "extended"}, {"a"}),
        ({"type:missing": "true"}, {"b", "c"}),
        ({"class-type": f"{CLASS}|group"}, {"a"}),
        ({"class-type": "group,plan"}, {"a", "b"}),
        ({"identifier": "COV-A"}, {"a"}),
        ({"identifier": f"{COVERAGE_IDS}|"}, {"a"}),
        ({"identifier:missing": "true"}, {"b", "c"}),
    ],
)
async def test_tokens(client, world, params, expected):
    assert await _keys(client, world, **params) == expected


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"class-value": "cb135"}, {"a"}),
        ({"class-value": "zoe"}, set()),
        ({"class-value:contains": "zoe"}, {"a"}),
        ({"class-value:exact": "PL9"}, {"b"}),
        ({"class-value:missing": "true"}, {"c"}),
        ({"dependent": "01"}, {"a"}),
        ({"dependent:missing": "true"}, {"b", "c"}),
    ],
)
async def test_strings(client, world, params, expected):
    assert await _keys(client, world, **params) == expected


# -- references -----------------------------------------------------------------------------


async def test_beneficiary_and_patient(client, world):
    assert await _keys(client, world, beneficiary=str(world["p1"])) == {"a"}
    assert await _keys(client, world, patient=f"Patient/{world['p2']}") == {"b"}
    # c's beneficiary is an external URL: present, but no local patient
    assert await _keys(client, world, **{"patient:missing": "false"}) == ALL


async def test_subscriber_policy_holder_payor(client, world):
    related = f"RelatedPerson/{world['rp']}"
    organization = f"Organization/{world['org']}"
    assert await _keys(client, world, subscriber=related) == {"a"}
    assert await _keys(client, world, subscriber=f"Patient/{world['p2']}") == {"b"}
    assert await _keys(client, world, **{"subscriber:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"policy-holder": organization}) == {"a"}
    assert await _keys(client, world, payor=organization) == {"a"}
    assert await _keys(client, world, payor=f"Patient/{world['p2']}") == {"b"}
    assert await _keys(client, world, **{"payor:identifier": "urn:p|P-9"}) == {"b"}
    assert await _status(client, payor=str(world["org"])) == 400  # ambiguous
    assert await _status(client, **{"payor:Location": "1"}) == 400


async def test_chaining(client, world):
    assert await _keys(client, world, **{"patient._id": str(world["p2"])}) == {"b"}
    assert await _keys(client, world, **{"payor:Organization.name": "Coverage"}) == {
        "a"
    }
    assert await _keys(
        client, world, **{"subscriber:RelatedPerson._id": str(world["rp"])}
    ) == {"a"}
    assert await _keys(
        client, world, **{"policy-holder:Organization.name": "Coverage"}
    ) == {"a"}


@pytest.mark.parametrize(
    ("include", "rtype", "key"),
    [
        ("Coverage:patient", "Patient", "p1"),
        ("Coverage:beneficiary", "Patient", "p1"),
        ("Coverage:subscriber", "RelatedPerson", "rp"),
        ("Coverage:policy-holder", "Organization", "org"),
        ("Coverage:payor", "Organization", "org"),
    ],
)
async def test_include(client, world, include, rtype, key):
    bundle = await _search(client, {"_id": str(world["a"]), "_include": include})
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "p1", "Coverage:patient", "a"),
        ("patients", "p1", "Coverage:beneficiary", "a"),
        ("patients", "p2", "Coverage:subscriber", "b"),
        ("patients", "p2", "Coverage:policy-holder", "b"),
        ("patients", "p2", "Coverage:payor", "b"),
        ("related-persons", "rp", "Coverage:subscriber", "a"),
        ("organizations", "org", "Coverage:policy-holder", "a"),
        ("organizations", "org", "Coverage:payor", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/", params={"_id": str(world[key]), "_revinclude": param}
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Coverage", "include") == {world[expected]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Coverage/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Organization/{world['org']}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


# -- result parameters and handling ---------------------------------------------------------


async def test_sort_count_and_handling(client, world):
    bundle = await _search(client, {"_sort": "-_id"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["b"], world["a"], world["c"]]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, status="active", dependent="02") == set()
    assert await _keys(client, world, colour="red") == ALL
    strict = await client.get(
        BASE + "/", params={"colour": "red"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400
    assert await _status(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"status": "draft"})
    assert post.json()["total"] == 1
