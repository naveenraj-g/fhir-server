"""FHIR R4 search over SupplyRequest (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/supplyrequest.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.supply_request.support import (
    API,
    BASE,
    SUPPLY_IDS,
    concept,
    create_healthcare_service,
    create_location,
    create_organization,
    create_patient,
    create_practitioner,
    create_supply,
    supply_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/supplyrequest-status"


@pytest.fixture
async def world(client):
    """a  active central-stock request of 2026-01-15 by the practitioner, from the
          organization, for the location, identifier SR-A
    b  completed request of 2026-03-01 by the patient, delivered to the patient, supplied by
          the organization or the healthcare service
    c  a bare request
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["pra"] = await create_practitioner(client)
    w["org"] = await create_organization(client)
    w["loc"] = await create_location(client)
    w["svc"] = await create_healthcare_service(client)
    w["a"] = await create_supply(
        client,
        supply_body(
            identifier=[{"system": SUPPLY_IDS, "value": "SR-A"}],
            status="active",
            category=concept("urn:category", "central", "Central stock"),
            authoredOn="2026-01-15",
            requester={"reference": f"Practitioner/{w['pra']}"},
            supplier=[{"reference": f"Organization/{w['org']}"}],
            deliverTo={"reference": f"Location/{w['loc']}"},
        ),
    )
    w["b"] = await create_supply(
        client,
        supply_body(
            status="completed",
            authoredOn="2026-03-01",
            requester={"reference": f"Patient/{w['pat']}"},
            supplier=[
                {"reference": f"HealthcareService/{w['svc']}"},
                {"identifier": {"system": "urn:s", "value": "S-9"}},
            ],
            deliverTo={"reference": f"Patient/{w['pat']}"},
        ),
    )
    w["c"] = await create_supply(client, supply_body())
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
        ("identifier", "SR-A", {"a"}),
        ("identifier", f"{SUPPLY_IDS}|", {"a"}),
        ("status", "active", {"a"}),
        ("status", f"{STATUS}|completed", {"b"}),
        ("status", "urn:other|active", set()),
        ("status", "nonsense", set()),
        ("status:not", "active", {"b", "c"}),
        ("status:missing", "true", {"c"}),
        ("date", "2026-01-15", {"a"}),
        ("date", "ge2026-02-01", {"b"}),
        ("date:missing", "true", {"c"}),
        ("category", "urn:category|central", {"a"}),
        ("category:text", "central", {"a"}),
        ("category:missing", "true", {"b", "c"}),
        ("supplier:identifier", "urn:s|S-9", {"b"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


async def test_references(client, world):
    patient = f"Patient/{world['pat']}"
    assert await _keys(client, world, requester=patient) == {"b"}
    assert await _keys(client, world, requester=f"Practitioner/{world['pra']}") == {"a"}
    assert await _keys(client, world, subject=f"Location/{world['loc']}") == {"a"}
    assert await _keys(client, world, subject=patient) == {"b"}
    assert await _keys(client, world, supplier=f"Organization/{world['org']}") == {"a"}
    assert await _keys(
        client, world, **{"supplier:HealthcareService": str(world["svc"])}
    ) == {"b"}
    assert await _keys(client, world, **{"supplier:missing": "true"}) == {"c"}
    # several target types, so a bare id is ambiguous
    for name in ("requester", "subject", "supplier"):
        assert await _status_code(client, **{name: "1"}) == 400, name
    # R4 defines no `patient` parameter, so it is ignored
    assert await _keys(client, world, patient=str(world["pat"])) == ALL


async def test_chaining(client, world):
    for name, key, record in (
        ("requester:Practitioner", "pra", "a"),
        ("subject:Location", "loc", "a"),
        ("supplier:Organization", "org", "a"),
        ("supplier:HealthcareService", "svc", "b"),
    ):
        found = await _keys(client, world, **{f"{name}._id": str(world[key])})
        assert found == {record}, name


@pytest.mark.parametrize(
    ("record", "param", "rtype", "target"),
    [
        ("a", "requester", "Practitioner", "pra"),
        ("a", "subject", "Location", "loc"),
        ("a", "supplier", "Organization", "org"),
        ("b", "requester", "Patient", "pat"),
        ("b", "supplier", "HealthcareService", "svc"),
    ],
)
async def test_include(client, world, record, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world[record]), "_include": f"SupplyRequest:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param", "found"),
    [
        ("patients", "pat", "requester", "b"),
        ("patients", "pat", "subject", "b"),
        ("practitioners", "pra", "requester", "a"),
        ("organizations", "org", "supplier", "a"),
        ("locations", "loc", "subject", "a"),
        ("healthcare-services", "svc", "supplier", "b"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, found):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"SupplyRequest:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "SupplyRequest", "include") == {world[found]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"SupplyRequest/{world['a']}"}],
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
    for name in ("status", "identifier", "category", "requester", "supplier"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "SR-A"})
    assert post.json()["total"] == 1
