"""FHIR R4 search over Account (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/account.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.account.support import (
    ACCOUNT_IDS,
    API,
    BASE,
    account_body,
    concept,
    create_account,
    create_encounter,
    create_location,
    create_organization,
    create_patient,
    create_practitioner,
    encounter_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/account-status"


@pytest.fixture
async def world(client):
    """c  a minimal on-hold account with no subject
    a  active "Inpatient account of Zoë" for patient p1 and the location, owned by the
       organization: identifier ACC-A, billing type, service period January 2026, billed by an
       encounter
    b  inactive "Research fund" for the practitioner and a logical subject, open ended from
       2026-03-01
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["pr"] = await create_practitioner(client)
    w["org"] = await create_organization(client, name="Account Org")
    w["loc"] = await create_location(client)
    w["c"] = await create_account(client, account_body(status="on-hold"))
    w["a"] = await create_account(
        client,
        account_body(
            identifier=[{"system": ACCOUNT_IDS, "value": "ACC-A"}],
            type=concept("urn:type", "PBILLACCT", "patient billing account"),
            name="Inpatient account of Zoë",
            subject=[
                {"reference": f"Patient/{w['p1']}"},
                {"reference": f"Location/{w['loc']}"},
            ],
            servicePeriod={"start": "2026-01-15", "end": "2026-01-20"},
            owner={"reference": f"Organization/{w['org']}"},
        ),
    )
    w["b"] = await create_account(
        client,
        account_body(
            status="inactive",
            name="Research fund",
            subject=[
                {"reference": f"Practitioner/{w['pr']}"},
                {"identifier": {"system": "urn:s", "value": "S-9"}},
            ],
            servicePeriod={"start": "2026-03-01"},
        ),
    )
    w["enc"] = await create_encounter(
        client,
        encounter_body(
            subject={"reference": f"Patient/{w['p1']}"},
            account=[{"reference": f"Account/{w['a']}"}],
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


# -- code, string, date, tokens -------------------------------------------------------------


async def test_status(client, world):
    assert await _keys(client, world, status="active") == {"a"}
    assert await _keys(client, world, status=f"{STATUS}|on-hold") == {"c"}
    assert await _keys(client, world, status="|active") == set()
    assert await _keys(client, world, status="broken") == set()
    assert await _keys(client, world, status="active,inactive") == {"a", "b"}
    assert await _keys(client, world, **{"status:not": "active"}) == {"b", "c"}


async def test_name_and_period(client, world):
    assert await _keys(client, world, name="inpatient") == {"a"}
    assert await _keys(client, world, name="zoe") == set()  # starts-with
    assert await _keys(client, world, **{"name:contains": "zoe"}) == {"a"}
    assert await _keys(client, world, **{"name:exact": "Research fund"}) == {"b"}
    assert await _keys(client, world, **{"name:missing": "true"}) == {"c"}
    assert await _keys(client, world, period="2026-01") == {"a"}
    assert await _keys(client, world, period="gt2026-06-01") == {"b"}  # open ended
    assert await _keys(client, world, **{"period:missing": "true"}) == {"c"}


async def test_identifier_and_type(client, world):
    assert await _keys(client, world, identifier="ACC-A") == {"a"}
    assert await _keys(client, world, identifier=f"{ACCOUNT_IDS}|") == {"a"}
    assert await _keys(client, world, type="urn:type|PBILLACCT") == {"a"}
    assert await _keys(client, world, **{"type:text": "patient"}) == {"a"}
    assert await _keys(client, world, **{"type:missing": "true"}) == {"b", "c"}


# -- references -----------------------------------------------------------------------------


async def test_subject_and_patient(client, world):
    assert await _keys(client, world, subject=f"Patient/{world['p1']}") == {"a"}
    assert await _keys(client, world, subject=f"Location/{world['loc']}") == {"a"}
    assert await _keys(client, world, subject=f"Practitioner/{world['pr']}") == {"b"}
    assert await _keys(client, world, **{"subject:identifier": "urn:s|S-9"}) == {"b"}
    assert await _keys(client, world, **{"subject:missing": "true"}) == {"c"}
    assert await _keys(client, world, patient=str(world["p1"])) == {"a"}
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"b", "c"}
    assert await _status(client, subject=str(world["p1"])) == 400  # ambiguous
    assert await _status(client, **{"subject:Group": "1"}) == 400


async def test_owner(client, world):
    assert await _keys(client, world, owner=str(world["org"])) == {"a"}
    assert await _keys(client, world, **{"owner:missing": "true"}) == {"b", "c"}


async def test_chaining(client, world):
    assert await _keys(client, world, **{"patient._id": str(world["p1"])}) == {"a"}
    assert await _keys(client, world, **{"owner.name": "Account"}) == {"a"}
    assert await _keys(client, world, **{"subject:Location.name": "Account"}) == {"a"}


@pytest.mark.parametrize(
    ("param", "rtype", "key"),
    [
        ("patient", "Patient", "p1"),
        ("subject", "Location", "loc"),
        ("owner", "Organization", "org"),
    ],
)
async def test_include(client, world, param, rtype, key):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"Account:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "p1", "patient", "a"),
        ("patients", "p1", "subject", "a"),
        ("practitioners", "pr", "subject", "b"),
        ("locations", "loc", "subject", "a"),
        ("organizations", "org", "owner", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"Account:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Account", "include") == {world[expected]}


async def test_encounter_links_both_ways(client, world):
    revincluded = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Encounter:account"}
    )
    assert _of_type(revincluded, "Encounter", "include") == {world["enc"]}
    chained = await client.get(
        f"{API}/encounters/", params={"account.name": "Inpatient"}
    )
    assert chained.status_code == 200, chained.text
    assert _of_type(chained.json(), "Encounter", "match") == {world["enc"]}
    included = await client.get(
        f"{API}/encounters/",
        params={"_id": str(world["enc"]), "_include": "Encounter:account"},
    )
    assert _of_type(included.json(), "Account", "include") == {world["a"]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Account/{world['a']}"}],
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
    assert await _keys(client, world, status="active", name="Research") == set()
    assert await _keys(client, world, colour="red") == ALL
    strict = await client.get(
        BASE + "/", params={"colour": "red"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400
    assert await _status(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"status": "on-hold"})
    assert post.json()["total"] == 1
