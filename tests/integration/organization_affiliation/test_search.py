"""FHIR R4 search over OrganizationAffiliation (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/organizationaffiliation.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.organization_affiliation.support import (
    AFFILIATION_IDS,
    API,
    BASE,
    ROLE,
    SNOMED,
    affiliation_body,
    concept,
    create_affiliation,
    create_practitioner,
    create_targets,
)

ALL = {"a", "b", "c"}


@pytest.fixture
async def world(client):
    """a  active 2026 affiliation of the participating organization with the primary one, in
          a network, at a location, through a service and an endpoint; role provider, specialty
          general medicine, a phone and an email; identifier OA-A
    b  inactive 2024 affiliation, role payer, a phone only
    c  nothing at all
    """
    w = await create_targets(client)
    w["pra"] = await create_practitioner(client)
    w["a"] = await create_affiliation(
        client,
        affiliation_body(
            identifier=[{"system": AFFILIATION_IDS, "value": "OA-A"}],
            active=True,
            period={"start": "2026-01-01", "end": "2026-12-31"},
            organization={"reference": f"Organization/{w['primary']}"},
            participatingOrganization={
                "reference": f"Organization/{w['participating']}"
            },
            network=[{"reference": f"Organization/{w['network']}"}],
            code=[concept(ROLE, "provider")],
            specialty=[concept(SNOMED, "394802001")],
            location=[{"reference": f"Location/{w['location']}"}],
            healthcareService=[{"reference": f"HealthcareService/{w['service']}"}],
            telecom=[
                {"system": "phone", "value": "555-9988", "use": "work"},
                {"system": "email", "value": "contact@fhir-server.dev"},
            ],
            endpoint=[{"reference": f"Endpoint/{w['endpoint']}"}],
        ),
    )
    w["b"] = await create_affiliation(
        client,
        affiliation_body(
            active=False,
            period={"start": "2024-01-01", "end": "2024-12-31"},
            code=[concept(ROLE, "payer")],
            telecom=[{"system": "phone", "value": "555-0000"}],
        ),
    )
    w["c"] = await create_affiliation(client, affiliation_body())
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
        ("identifier", "OA-A", {"a"}),
        ("identifier", f"{AFFILIATION_IDS}|", {"a"}),
        ("identifier:missing", "true", {"b", "c"}),
        ("active", "true", {"a"}),
        ("active", "false", {"b"}),
        ("active:not", "true", {"b", "c"}),
        ("active:missing", "true", {"c"}),
        ("date", "2026", {"a"}),
        ("date", "gt2026-06-01", {"a"}),
        ("date", "ge2025-01-01", {"a"}),
        ("date", "lt2025", {"b"}),
        ("role", "provider", {"a"}),
        ("role", f"{ROLE}|payer", {"b"}),
        ("role", "urn:other|provider", set()),
        ("role:not", "provider", {"b", "c"}),
        ("role:missing", "true", {"c"}),
        ("specialty", f"{SNOMED}|394802001", {"a"}),
        ("specialty", "394802001", {"a"}),
        ("specialty:missing", "true", {"b", "c"}),
        ("telecom", "555-9988", {"a"}),
        ("telecom", "work|555-9988", {"a"}),
        ("phone", "555-0000", {"b"}),
        ("phone", "contact@fhir-server.dev", set()),
        ("email", "contact@fhir-server.dev", {"a"}),
        ("email:missing", "true", {"b", "c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("primary-organization", "Organization", "primary"),
        ("participating-organization", "Organization", "participating"),
        ("network", "Organization", "network"),
        ("location", "Location", "location"),
        ("service", "HealthcareService", "service"),
        ("endpoint", "Endpoint", "endpoint"),
    ],
)
async def test_references(client, world, param, rtype, target):
    assert await _keys(client, world, **{param: str(world[target])}) == {"a"}
    assert await _keys(client, world, **{param: f"{rtype}/{world[target]}"}) == {"a"}
    assert await _keys(client, world, **{f"{param}:missing": "false"}) == {"a"}
    assert await _keys(client, world, **{f"{param}:missing": "true"}) == {"b", "c"}
    chained = {f"{param}._id": str(world[target])}
    assert await _keys(client, world, **chained) == {"a"}


async def test_a_type_is_part_of_the_reference_match(client, world):
    assert (
        await _keys(client, world, location=f"Organization/{world['location']}")
        == set()
    )
    assert await _keys(client, world, network=f"Location/{world['network']}") == set()


async def test_chaining_through_a_name(client, world):
    assert await _keys(client, world, **{"primary-organization.name": "primary"}) == {
        "a"
    }
    assert await _keys(
        client, world, **{"participating-organization.name": "partic"}
    ) == {"a"}


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("primary-organization", "Organization", "primary"),
        ("participating-organization", "Organization", "participating"),
        ("network", "Organization", "network"),
        ("location", "Location", "location"),
        ("service", "HealthcareService", "service"),
        ("endpoint", "Endpoint", "endpoint"),
    ],
)
async def test_include(client, world, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"OrganizationAffiliation:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param"),
    [
        ("organizations", "primary", "primary-organization"),
        ("organizations", "participating", "participating-organization"),
        ("organizations", "network", "network"),
        ("locations", "location", "location"),
        ("healthcare-services", "service", "service"),
        ("endpoints", "endpoint", "endpoint"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param):
    resp = await client.get(
        f"{API}/{route}/",
        params={
            "_id": str(world[key]),
            "_revinclude": f"OrganizationAffiliation:{param}",
        },
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "OrganizationAffiliation", "include") == {world["a"]}


async def test_entry_full_url_uses_the_route(client, world):
    bundle = await _search(client, {"_id": str(world["a"])})
    assert bundle["entry"][0]["fullUrl"].endswith(
        f"/organization-affiliations/{world['a']}"
    )


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"OrganizationAffiliation/{world['a']}"}],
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
    for name in (
        "active",
        "date",
        "endpoint",
        "identifier",
        "location",
        "network",
        "participating-organization",
        "primary-organization",
        "role",
        "service",
        "specialty",
    ):
        assert await _status_code(client, _sort=name) == 200, name
    ids = [
        int(e["resource"]["id"])
        for e in (await _search(client, {"_sort": "date"}))["entry"]
    ]
    assert ids.index(world["b"]) < ids.index(world["a"])
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, active="maybe") == 400
    assert await _status_code(client, **{"role:exact": "provider"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "OA-A"})
    assert post.json()["total"] == 1
