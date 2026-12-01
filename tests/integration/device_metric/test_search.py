"""FHIR R4 search over DeviceMetric (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/devicemetric.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.device_metric.support import (
    API,
    BASE,
    METRIC_IDS,
    concept,
    create_device,
    create_media,
    create_metric,
    create_observation,
    create_patient,
    media_body,
    metric_body,
    observation_body,
)

ALL = {"a", "b", "c"}
CATEGORY = "http://hl7.org/fhir/metric-category"


@pytest.fixture
async def world(client):
    """a  a measurement of device `dev` (source), parent `other`, identifier DM-A, coded 150456
    b  a setting whose source is `other`
    c  a bare calculation
    """
    w = {}
    w["dev"] = await create_device(client)
    w["other"] = await create_device(client)
    w["a"] = await create_metric(
        client,
        metric_body(
            identifier=[{"system": METRIC_IDS, "value": "DM-A"}],
            type=concept("urn:mdc", "150456", "SpO2"),
            source={"reference": f"Device/{w['dev']}"},
            parent={"reference": f"Device/{w['other']}"},
        ),
    )
    w["b"] = await create_metric(
        client,
        metric_body(category="setting", source={"reference": f"Device/{w['other']}"}),
    )
    w["c"] = await create_metric(client, metric_body(category="calculation"))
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
        ("identifier", "DM-A", {"a"}),
        ("identifier", f"{METRIC_IDS}|", {"a"}),
        ("identifier:missing", "true", {"b", "c"}),
        ("category", "measurement", {"a"}),
        ("category", f"{CATEGORY}|setting", {"b"}),
        ("category", "urn:other|setting", set()),
        ("category", "nonsense", set()),
        ("category:not", "measurement", {"b", "c"}),
        ("type", "urn:mdc|150456", {"a"}),
        ("type:text", "spo2", {"a"}),
        ("type:text", "heart", {"b", "c"}),
        ("type:not", "150456", {"b", "c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


async def test_references(client, world):
    assert await _keys(client, world, source=str(world["dev"])) == {"a"}
    assert await _keys(client, world, source=f"Device/{world['other']}") == {"b"}
    assert await _keys(client, world, parent=str(world["other"])) == {"a"}
    assert await _keys(client, world, **{"parent:missing": "true"}) == {"b", "c"}


async def test_chaining(client, world):
    assert await _keys(client, world, **{"source._id": str(world["dev"])}) == {"a"}
    assert await _keys(client, world, **{"parent._id": str(world["other"])}) == {"a"}


@pytest.mark.parametrize(("param", "target"), [("source", "dev"), ("parent", "other")])
async def test_include(client, world, param, target):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"DeviceMetric:{param}"}
    )
    assert _of_type(bundle, "Device", "include") == {world[target]}


@pytest.mark.parametrize(
    ("target", "param", "expected"),
    [("dev", "source", "a"), ("other", "source", "b"), ("other", "parent", "a")],
)
async def test_revinclude_from_device(client, world, target, param, expected):
    resp = await client.get(
        f"{API}/devices/",
        params={"_id": str(world[target]), "_revinclude": f"DeviceMetric:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "DeviceMetric", "include") == {world[expected]}


async def test_resources_that_name_a_metric(client, world):
    reference = {"reference": f"DeviceMetric/{world['a']}"}
    patient = await create_patient(client)
    observation = await create_observation(
        client, observation_body(patient, device=reference)
    )
    media = await create_media(client, media_body(device=reference))
    for param, rtype, expected in (
        ("Observation:device", "Observation", observation),
        ("Media:device", "Media", media),
    ):
        bundle = await _search(client, {"_id": str(world["a"]), "_revinclude": param})
        assert _of_type(bundle, rtype, "include") == {expected}, param

    for route, rtype, record in (
        ("observations", "Observation", observation),
        ("media", "Media", media),
    ):
        chained = await client.get(
            f"{API}/{route}/",
            params={"device:DeviceMetric.category": "measurement"},
        )
        assert chained.json()["total"] == 1, chained.text
        included = await client.get(
            f"{API}/{route}/",
            params={"_id": str(record), "_include": f"{rtype}:device"},
        )
        assert _of_type(included.json(), "DeviceMetric", "include") == {world["a"]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"DeviceMetric/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Device/{world['dev']}"}}],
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
    for name in ("category", "type", "source", "parent", "_id", "_lastUpdated"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"category:exact": "setting"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "DM-A"})
    assert post.json()["total"] == 1
