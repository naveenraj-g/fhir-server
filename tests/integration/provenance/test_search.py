"""FHIR R4 search over Provenance (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/provenance.html#search).

One block per search parameter, then chaining, `_include`, the `_revinclude=Provenance:target`
every resource supports, result parameters and handling.
"""

import pytest

from tests.integration.provenance.support import (
    AGENT_TYPE,
    API,
    BASE,
    ROLE,
    SIGNATURE,
    concept,
    create_location,
    create_organization,
    create_patient,
    create_practitioner,
    create_provenance,
    provenance_body,
)

ALL = {"a", "b", "c"}


@pytest.fixture
async def world(client):
    """a  patient p1 (versioned reference) and an observation of p1; by the practitioner as
       author; the organization as source entity; at the location; signed; occurred
       2026-01-15, recorded 2026-01-15
    b  patient p2; by the organization as verifier; recorded 2026-06-01; occurred as a Period
    c  a logical target and a logical agent; recorded 2025-12-31
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["pr"] = await create_practitioner(client)
    w["org"] = await create_organization(client, name="Provenance Org")
    w["loc"] = await create_location(client)
    observation = await client.post(
        f"{API}/observations/",
        json={
            "status": "final",
            "code": {"text": "rate"},
            "subject": {"reference": f"Patient/{w['p1']}"},
        },
    )
    assert observation.status_code == 201, observation.text
    w["obs"] = int(observation.json()["id"])
    w["a"] = await create_provenance(
        client,
        provenance_body(
            [
                {"reference": f"Patient/{w['p1']}/_history/2"},
                {"reference": f"Observation/{w['obs']}"},
            ],
            occurredDateTime="2026-01-15T10:00:00Z",
            location={"reference": f"Location/{w['loc']}"},
            agent=[
                {
                    "type": concept(AGENT_TYPE, "author", "Author"),
                    "role": [concept(ROLE, "AGNT", "agent")],
                    "who": {"reference": f"Practitioner/{w['pr']}"},
                }
            ],
            entity=[
                {"role": "source", "what": {"reference": f"Organization/{w['org']}"}}
            ],
            signature=[
                {
                    "type": [{"system": SIGNATURE, "code": "1.2.840.10065.1.12.1.1"}],
                    "when": "2026-01-15T10:05:00Z",
                    "who": {"display": "signer"},
                }
            ],
        ),
    )
    b = provenance_body([{"reference": f"Patient/{w['p2']}"}])
    b["recorded"] = "2026-06-01T08:00:00Z"
    b["occurredPeriod"] = {"start": "2026-05-01", "end": "2026-05-31"}
    b["agent"] = [
        {
            "type": concept(AGENT_TYPE, "verifier"),
            "who": {"reference": f"Organization/{w['org']}"},
        }
    ]
    w["b"] = await create_provenance(client, b)
    c = provenance_body(
        [{"identifier": {"system": "urn:t", "value": "T-9"}}],
        {"identifier": {"system": "urn:a", "value": "A-9"}},
    )
    c["recorded"] = "2025-12-31T23:00:00Z"
    w["c"] = await create_provenance(client, c)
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


# -- dates ----------------------------------------------------------------------------------


async def test_recorded(client, world):
    assert await _keys(client, world, recorded="2026-01-15") == {"a"}
    assert await _keys(client, world, recorded="2026") == {"a", "b"}
    assert await _keys(client, world, recorded="lt2026") == {"c"}
    assert await _keys(client, world, recorded="ge2026-06-01") == {"b"}


async def test_when_reads_only_a_date_time(client, world):
    assert await _keys(client, world, when="2026-01-15") == {"a"}
    assert await _keys(client, world, when="2026-05") == set()  # b has a Period
    assert await _keys(client, world, **{"when:missing": "true"}) == {"b", "c"}


# -- tokens ---------------------------------------------------------------------------------


async def test_agent_type_and_role(client, world):
    assert await _keys(client, world, **{"agent-type": "author"}) == {"a"}
    both = {"agent-type": f"{AGENT_TYPE}|author,{AGENT_TYPE}|verifier"}
    assert await _keys(client, world, **both) == {"a", "b"}
    assert await _keys(client, world, **{"agent-type:text": "auth"}) == {"a"}
    assert await _keys(client, world, **{"agent-role": f"{ROLE}|AGNT"}) == {"a"}
    assert await _keys(client, world, **{"agent-role:missing": "true"}) == {"b", "c"}


async def test_signature_type(client, world):
    value = f"{SIGNATURE}|1.2.840.10065.1.12.1.1"
    assert await _keys(client, world, **{"signature-type": value}) == {"a"}
    assert await _keys(client, world, **{"signature-type": "urn:x|1"}) == set()


# -- references -----------------------------------------------------------------------------


async def test_target_and_patient(client, world):
    p1 = f"Patient/{world['p1']}"
    # the stored reference is versioned: it is still found by the resource
    assert await _keys(client, world, target=p1) == {"a"}
    assert await _keys(client, world, **{"target:Patient": str(world["p1"])}) == {"a"}
    assert await _keys(client, world, target=f"Observation/{world['obs']}") == {"a"}
    assert await _status(client, target=str(world["p1"])) == 400  # ambiguous
    assert await _keys(client, world, patient=str(world["p1"])) == {"a"}
    assert await _keys(client, world, patient=f"Patient/{world['p2']}") == {"b"}
    assert await _keys(client, world, patient=str(world["obs"])) == set()
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"c"}
    logical = {"target:identifier": "urn:t|T-9"}
    assert await _keys(client, world, **logical) == {"c"}


async def test_agent_entity_location(client, world):
    assert await _keys(client, world, agent=f"Practitioner/{world['pr']}") == {"a"}
    assert await _keys(client, world, agent=f"Organization/{world['org']}") == {"b"}
    assert await _keys(client, world, **{"agent:identifier": "urn:a|A-9"}) == {"c"}
    assert await _status(client, **{"agent:Observation": "1"}) == 400
    assert await _keys(client, world, entity=f"Organization/{world['org']}") == {"a"}
    assert await _keys(client, world, **{"entity:missing": "true"}) == {"b", "c"}
    assert await _keys(client, world, location=str(world["loc"])) == {"a"}


async def test_chaining(client, world):
    chained = {"patient._id": str(world["p2"])}
    assert await _keys(client, world, **chained) == {"b"}
    assert await _keys(client, world, **{"agent:Organization.name": "Prov"}) == {"b"}
    assert await _keys(client, world, **{"entity:Organization.name": "Prov"}) == {"a"}
    assert await _keys(client, world, **{"target:Observation.code:text": "rate"}) == {
        "a"
    }
    assert await _status(client, **{"target.name": "x"}) == 400


@pytest.mark.parametrize(
    ("include", "rtype", "key"),
    [
        ("Provenance:patient", "Patient", "p1"),
        ("Provenance:target:Observation", "Observation", "obs"),
        ("Provenance:agent", "Practitioner", "pr"),
        ("Provenance:entity", "Organization", "org"),
        ("Provenance:location", "Location", "loc"),
    ],
)
async def test_include(client, world, include, rtype, key):
    bundle = await _search(client, {"_id": str(world["a"]), "_include": include})
    assert _of_type(bundle, rtype, "include") == {world[key]}


# -- _revinclude=Provenance:target, on any resource ------------------------------------------


@pytest.mark.parametrize(
    ("route", "key", "found"),
    [
        ("patients", "p1", "a"),
        ("patients", "p2", "b"),
        ("observations", "obs", "a"),
    ],
)
async def test_every_resource_can_ask_for_its_provenance(
    client, world, route, key, found
):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": "Provenance:target"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Provenance", "include") == {world[found]}


async def test_revinclude_matches_the_type_not_just_the_number(client, world):
    """The location is not a target of anything, whatever its number."""
    resp = await client.get(
        f"{API}/locations/",
        params={"_id": str(world["loc"]), "_revinclude": "Provenance:target"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Provenance", "include") == set()


async def test_revinclude_is_scoped_to_the_organization_and_listed(client, world):
    metadata = (await client.get(f"{API}/metadata")).json()
    resources = {r["type"]: r for r in metadata["rest"][0]["resource"]}
    for rtype in ("Patient", "Organization", "Provenance"):
        assert "Provenance:target" in resources[rtype]["searchRevInclude"]


# -- result parameters and handling ---------------------------------------------------------


async def test_sort_count_and_handling(client, world):
    bundle = await _search(client, {"_sort": "recorded"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["c"], world["a"], world["b"]]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, recorded="2026", patient=str(world["p2"])) == {
        "b"
    }
    assert await _keys(client, world, colour="red") == ALL
    strict = await client.get(
        BASE + "/", params={"colour": "red"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400
    post = await client.post(BASE + "/_search", data={"agent-type": "author"})
    assert post.json()["total"] == 1
