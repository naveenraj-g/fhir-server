"""FHIR R4 search over DeviceUseStatement (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/deviceusestatement.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.device_use_statement.support import (
    API,
    BASE,
    STATEMENT_IDS,
    create_device,
    create_group,
    create_patient,
    create_statement,
    statement_body,
)

ALL = {"a", "b", "c"}


@pytest.fixture
async def world(client):
    """a  the patient using device `dev`, identifier DUS-A
    b  a group using device `other`
    c  references elsewhere only
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["grp"] = await create_group(client)
    w["dev"] = await create_device(client)
    w["other"] = await create_device(client)
    w["a"] = await create_statement(
        client,
        statement_body(
            identifier=[{"system": STATEMENT_IDS, "value": "DUS-A"}],
            subject={"reference": f"Patient/{w['pat']}"},
            device={"reference": f"Device/{w['dev']}"},
        ),
    )
    w["b"] = await create_statement(
        client,
        statement_body(
            subject={"reference": f"Group/{w['grp']}"},
            device={"reference": f"Device/{w['other']}"},
        ),
    )
    w["c"] = await create_statement(
        client,
        statement_body(
            device={"identifier": {"system": "urn:d", "value": "D-1"}},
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


async def _status_code(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).status_code


async def test_identifier(client, world):
    assert await _keys(client, world, identifier="DUS-A") == {"a"}
    assert await _keys(client, world, identifier=f"{STATEMENT_IDS}|") == {"a"}
    assert await _keys(client, world, **{"identifier:not": "DUS-A"}) == {"b", "c"}
    assert await _keys(client, world, **{"identifier:missing": "true"}) == {"b", "c"}


async def test_subject_and_patient(client, world):
    assert await _keys(client, world, patient=str(world["pat"])) == {"a"}
    assert await _keys(client, world, subject=f"Patient/{world['pat']}") == {"a"}
    assert await _keys(client, world, subject=f"Group/{world['grp']}") == {"b"}
    assert await _keys(client, world, **{"subject:Group": str(world["grp"])}) == {"b"}
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"b", "c"}
    # more than one target type, so a bare id is ambiguous
    assert await _status_code(client, subject=str(world["pat"])) == 400


async def test_device(client, world):
    assert await _keys(client, world, device=str(world["dev"])) == {"a"}
    assert await _keys(client, world, device=f"Device/{world['other']}") == {"b"}
    assert await _keys(client, world, **{"device:identifier": "urn:d|D-1"}) == {"c"}


async def test_chaining(client, world):
    assert await _keys(client, world, **{"device._id": str(world["dev"])}) == {"a"}
    assert await _keys(client, world, **{"subject:Group._id": str(world["grp"])}) == {
        "b"
    }
    assert await _keys(client, world, **{"patient._id": str(world["pat"])}) == {"a"}


@pytest.mark.parametrize(
    ("key", "param", "rtype", "target"),
    [
        ("a", "patient", "Patient", "pat"),
        ("b", "subject", "Group", "grp"),
        ("a", "device", "Device", "dev"),
    ],
)
async def test_include(client, world, key, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world[key]), "_include": f"DeviceUseStatement:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "pat", "patient", "a"),
        ("patients", "pat", "subject", "a"),
        ("groups", "grp", "subject", "b"),
        ("devices", "dev", "device", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={
            "_id": str(world[key]),
            "_revinclude": f"DeviceUseStatement:{param}",
        },
    )
    assert resp.status_code == 200, resp.text
    found = _of_type(resp.json(), "DeviceUseStatement", "include")
    assert found == {world[expected]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"DeviceUseStatement/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Patient/{world['pat']}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


async def test_sort_count_and_handling(client, world):
    bundle = await _search(
        client, {"_sort": "identifier", "identifier:missing": "false"}
    )
    assert [int(e["resource"]["id"]) for e in bundle["entry"]] == [world["a"]]
    for name in ("device", "subject", "patient", "_id", "_lastUpdated"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    # R4 defines no status search parameter
    assert await _keys(client, world, status="active") == ALL
    post = await client.post(BASE + "/_search", data={"identifier": "DUS-A"})
    assert post.json()["total"] == 1
