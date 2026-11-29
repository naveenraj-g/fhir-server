"""FHIR R4 search over CoverageEligibilityResponse (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/coverageeligibilityresponse.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.coverage_eligibility_response.support import (
    API,
    BASE,
    RESPONSE_IDS,
    create_organization,
    create_patient,
    create_practitioner,
    create_request,
    create_response,
    request_body,
    response_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/fm-status"
OUTCOME = "http://hl7.org/fhir/remittance-outcome"


@pytest.fixture
async def world(client):
    """c  a minimal queued draft response, created 2025-12-01, external patient, logical request
    a  complete active response for patient p1 to request `req`, asked by the practitioner,
       from the organization: identifier RESP-A, disposition, created 2026-01-16
    b  cancelled response with outcome error for patient p2, asked by the organization, with a
       logical insurer, created 2026-03-05
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["pr"] = await create_practitioner(client)
    w["org"] = await create_organization(client, name="Response Org")
    w["req"] = await create_request(
        client,
        request_body(identifier=[{"system": RESPONSE_IDS, "value": "ELIG-A"}]),
    )
    w["c"] = await create_response(
        client,
        response_body(status="draft", outcome="queued", created="2025-12-01"),
    )
    organization = {"reference": f"Organization/{w['org']}"}
    w["a"] = await create_response(
        client,
        response_body(
            identifier=[{"system": RESPONSE_IDS, "value": "RESP-A"}],
            patient={"reference": f"Patient/{w['p1']}"},
            requestor={"reference": f"Practitioner/{w['pr']}"},
            request={"reference": f"CoverageEligibilityRequest/{w['req']}"},
            disposition="Policy in force for Zoë",
            insurer=organization,
        ),
    )
    w["b"] = await create_response(
        client,
        response_body(
            status="cancelled",
            outcome="error",
            created="2026-03-05",
            patient={"reference": f"Patient/{w['p2']}"},
            requestor=organization,
            insurer={"identifier": {"system": "urn:i", "value": "I-9"}},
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


# -- codes, date, string, identifier --------------------------------------------------------


async def test_status_and_outcome(client, world):
    assert await _keys(client, world, status="active") == {"a"}
    assert await _keys(client, world, status=f"{STATUS}|cancelled") == {"b"}
    assert await _keys(client, world, status="|active") == set()
    assert await _keys(client, world, status="broken") == set()
    assert await _keys(client, world, **{"status:not": "active"}) == {"b", "c"}
    assert await _keys(client, world, outcome="complete") == {"a"}
    assert await _keys(client, world, outcome=f"{OUTCOME}|error") == {"b"}
    assert await _keys(client, world, outcome=f"{STATUS}|error") == set()
    assert await _keys(client, world, outcome="queued,error") == {"b", "c"}


async def test_created_disposition_identifier(client, world):
    assert await _keys(client, world, created="2026-01-16") == {"a"}
    assert await _keys(client, world, created="lt2026") == {"c"}
    assert await _keys(client, world, created="ge2026-03-01") == {"b"}
    assert await _keys(client, world, disposition="policy") == {"a"}
    assert await _keys(client, world, disposition="zoe") == set()  # starts-with
    assert await _keys(client, world, **{"disposition:contains": "zoe"}) == {"a"}
    assert await _keys(client, world, **{"disposition:missing": "true"}) == {"b", "c"}
    assert await _keys(client, world, identifier="RESP-A") == {"a"}
    assert await _keys(client, world, identifier=f"{RESPONSE_IDS}|") == {"a"}
    assert await _keys(client, world, **{"identifier:missing": "true"}) == {"b", "c"}


# -- references -----------------------------------------------------------------------------


async def test_references(client, world):
    organization = f"Organization/{world['org']}"
    assert await _keys(client, world, patient=str(world["p1"])) == {"a"}
    assert await _keys(client, world, patient=f"Patient/{world['p2']}") == {"b"}
    assert await _keys(client, world, request=str(world["req"])) == {"a"}
    assert await _keys(client, world, requestor=f"Practitioner/{world['pr']}") == {"a"}
    assert await _keys(client, world, requestor=organization) == {"b"}
    assert await _keys(client, world, insurer=str(world["org"])) == {"a"}
    assert await _keys(client, world, **{"insurer:identifier": "urn:i|I-9"}) == {"b"}
    assert await _keys(client, world, **{"requestor:missing": "true"}) == {"c"}
    assert await _status(client, requestor=str(world["org"])) == 400  # ambiguous
    assert await _status(client, **{"requestor:Location": "1"}) == 400


async def test_chaining(client, world):
    assert await _keys(client, world, **{"patient._id": str(world["p2"])}) == {"b"}
    assert await _keys(client, world, **{"request.identifier": "ELIG-A"}) == {"a"}
    assert await _keys(client, world, **{"insurer.name": "Response"}) == {"a"}
    assert await _keys(
        client, world, **{"requestor:Organization.name": "Response"}
    ) == {"b"}


@pytest.mark.parametrize(
    ("key", "param", "rtype", "target"),
    [
        ("a", "patient", "Patient", "p1"),
        ("a", "request", "CoverageEligibilityRequest", "req"),
        ("a", "requestor", "Practitioner", "pr"),
        ("a", "insurer", "Organization", "org"),
    ],
)
async def test_include(client, world, key, param, rtype, target):
    include = f"CoverageEligibilityResponse:{param}"
    bundle = await _search(client, {"_id": str(world[key]), "_include": include})
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "p1", "patient", "a"),
        ("coverage-eligibility-requests", "req", "request", "a"),
        ("practitioners", "pr", "requestor", "a"),
        ("organizations", "org", "requestor", "b"),
        ("organizations", "org", "insurer", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={
            "_id": str(world[key]),
            "_revinclude": f"CoverageEligibilityResponse:{param}",
        },
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "CoverageEligibilityResponse", "include") == {
        world[expected]
    }


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"CoverageEligibilityResponse/{world['a']}"}],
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
