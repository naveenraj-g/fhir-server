"""FHIR R4 search over CoverageEligibilityRequest (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/coverageeligibilityrequest.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.coverage_eligibility_request.support import (
    API,
    BASE,
    ELIGIBILITY_IDS,
    create_location,
    create_organization,
    create_patient,
    create_practitioner,
    create_request,
    request_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/fm-status"


@pytest.fixture
async def world(client):
    """c  a minimal draft request, created 2025-12-01, external patient
    a  active request for patient p1, entered by the practitioner, provided by the organization
       at the location, identifier ELIG-A, created 2026-01-15
    b  cancelled request for patient p2, provided by the practitioner, with a logical facility,
       created 2026-03-05
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["pr"] = await create_practitioner(client)
    w["org"] = await create_organization(client, name="Eligibility Org")
    w["loc"] = await create_location(client)
    w["c"] = await create_request(
        client, request_body(status="draft", created="2025-12-01")
    )
    practitioner = {"reference": f"Practitioner/{w['pr']}"}
    w["a"] = await create_request(
        client,
        request_body(
            identifier=[{"system": ELIGIBILITY_IDS, "value": "ELIG-A"}],
            patient={"reference": f"Patient/{w['p1']}"},
            enterer=practitioner,
            provider={"reference": f"Organization/{w['org']}"},
            facility={"reference": f"Location/{w['loc']}"},
        ),
    )
    w["b"] = await create_request(
        client,
        request_body(
            status="cancelled",
            created="2026-03-05",
            patient={"reference": f"Patient/{w['p2']}"},
            provider=practitioner,
            facility={"identifier": {"system": "urn:f", "value": "F-9"}},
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


# -- code, date, identifier -----------------------------------------------------------------


async def test_status(client, world):
    assert await _keys(client, world, status="active") == {"a"}
    assert await _keys(client, world, status=f"{STATUS}|cancelled") == {"b"}
    assert await _keys(client, world, status="|active") == set()
    assert await _keys(client, world, status="broken") == set()
    assert await _keys(client, world, status="active,draft") == {"a", "c"}
    assert await _keys(client, world, **{"status:not": "active"}) == {"b", "c"}


async def test_created(client, world):
    assert await _keys(client, world, created="2026-01-15") == {"a"}
    assert await _keys(client, world, created="lt2026") == {"c"}
    assert await _keys(client, world, created="ge2026-03-01") == {"b"}


async def test_identifier(client, world):
    assert await _keys(client, world, identifier="ELIG-A") == {"a"}
    assert await _keys(client, world, identifier=f"{ELIGIBILITY_IDS}|") == {"a"}
    assert await _keys(client, world, **{"identifier:missing": "true"}) == {"b", "c"}


# -- references -----------------------------------------------------------------------------


async def test_references(client, world):
    practitioner = f"Practitioner/{world['pr']}"
    assert await _keys(client, world, patient=str(world["p1"])) == {"a"}
    assert await _keys(client, world, patient=f"Patient/{world['p2']}") == {"b"}
    assert await _keys(client, world, enterer=practitioner) == {"a"}
    assert await _keys(client, world, provider=practitioner) == {"b"}
    assert await _keys(client, world, provider=f"Organization/{world['org']}") == {"a"}
    assert await _keys(client, world, facility=str(world["loc"])) == {"a"}
    assert await _keys(client, world, **{"facility:identifier": "urn:f|F-9"}) == {"b"}
    assert await _keys(client, world, **{"facility:missing": "true"}) == {"c"}
    assert await _status(client, provider=str(world["org"])) == 400  # ambiguous
    assert await _status(client, **{"enterer:Organization": "1"}) == 400


async def test_chaining(client, world):
    assert await _keys(client, world, **{"patient._id": str(world["p2"])}) == {"b"}
    assert await _keys(client, world, **{"facility.name": "Eligibility"}) == {"a"}
    assert await _keys(
        client, world, **{"provider:Organization.name": "Eligibility"}
    ) == {"a"}


@pytest.mark.parametrize(
    ("param", "rtype", "key"),
    [
        ("patient", "Patient", "p1"),
        ("enterer", "Practitioner", "pr"),
        ("provider", "Organization", "org"),
        ("facility", "Location", "loc"),
    ],
)
async def test_include(client, world, param, rtype, key):
    include = f"CoverageEligibilityRequest:{param}"
    bundle = await _search(client, {"_id": str(world["a"]), "_include": include})
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "p1", "patient", "a"),
        ("practitioners", "pr", "enterer", "a"),
        ("practitioners", "pr", "provider", "b"),
        ("organizations", "org", "provider", "a"),
        ("locations", "loc", "facility", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={
            "_id": str(world[key]),
            "_revinclude": f"CoverageEligibilityRequest:{param}",
        },
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "CoverageEligibilityRequest", "include") == {
        world[expected]
    }


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"CoverageEligibilityRequest/{world['a']}"}],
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
    bundle = await _search(client, {"_sort": "created"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["c"], world["a"], world["b"]]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, status="active", created="lt2026") == set()
    assert await _keys(client, world, colour="red") == ALL
    strict = await client.get(
        BASE + "/", params={"colour": "red"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400
    assert await _status(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"status": "draft"})
    assert post.json()["total"] == 1
