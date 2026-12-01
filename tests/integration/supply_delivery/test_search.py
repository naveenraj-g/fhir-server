"""FHIR R4 search over SupplyDelivery (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/supplydelivery.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.supply_delivery.support import (
    API,
    BASE,
    DELIVERY_IDS,
    charge_item_body,
    create_charge_item,
    create_delivery,
    create_organization,
    create_patient,
    create_practitioner,
    delivery_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/supplydelivery-status"


@pytest.fixture
async def world(client):
    """a  completed delivery for the patient, supplied by the organization and received by
          the practitioner, identifier SD-A
    b  delivery in progress, supplied by the practitioner
    c  a bare delivery
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["pra"] = await create_practitioner(client)
    w["org"] = await create_organization(client)
    w["a"] = await create_delivery(
        client,
        delivery_body(
            identifier=[{"system": DELIVERY_IDS, "value": "SD-A"}],
            status="completed",
            patient={"reference": f"Patient/{w['pat']}"},
            supplier={"reference": f"Organization/{w['org']}"},
            receiver=[
                {"reference": f"Practitioner/{w['pra']}"},
                {"identifier": {"system": "urn:r", "value": "R-9"}},
            ],
        ),
    )
    w["b"] = await create_delivery(
        client,
        delivery_body(
            status="in-progress",
            supplier={"reference": f"Practitioner/{w['pra']}"},
        ),
    )
    w["c"] = await create_delivery(client, delivery_body())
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
        ("identifier", "SD-A", {"a"}),
        ("identifier", f"{DELIVERY_IDS}|", {"a"}),
        ("status", "completed", {"a"}),
        ("status", f"{STATUS}|in-progress", {"b"}),
        ("status", "urn:other|completed", set()),
        ("status", "nonsense", set()),
        ("status:not", "completed", {"b", "c"}),
        ("status:missing", "true", {"c"}),
        ("receiver:identifier", "urn:r|R-9", {"a"}),
        ("receiver:missing", "true", {"b", "c"}),
        ("supplier:missing", "true", {"c"}),
        ("patient:missing", "true", {"b", "c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


async def test_references(client, world):
    practitioner = f"Practitioner/{world['pra']}"
    assert await _keys(client, world, patient=str(world["pat"])) == {"a"}
    assert await _keys(client, world, patient=f"Patient/{world['pat']}") == {"a"}
    assert await _keys(client, world, supplier=f"Organization/{world['org']}") == {"a"}
    assert await _keys(client, world, supplier=practitioner) == {"b"}
    assert await _keys(client, world, receiver=practitioner) == {"a"}
    # several target types, so a bare id is ambiguous
    for name in ("supplier", "receiver"):
        assert await _status_code(client, **{name: "1"}) == 400, name


async def test_chaining(client, world):
    for name, key, record in (
        ("patient", "pat", "a"),
        ("supplier:Organization", "org", "a"),
        ("supplier:Practitioner", "pra", "b"),
        ("receiver:Practitioner", "pra", "a"),
    ):
        found = await _keys(client, world, **{f"{name}._id": str(world[key])})
        assert found == {record}, name


@pytest.mark.parametrize(
    ("record", "param", "rtype", "target"),
    [
        ("a", "patient", "Patient", "pat"),
        ("a", "supplier", "Organization", "org"),
        ("a", "receiver", "Practitioner", "pra"),
        ("b", "supplier", "Practitioner", "pra"),
    ],
)
async def test_include(client, world, record, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world[record]), "_include": f"SupplyDelivery:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param", "found"),
    [
        ("patients", "pat", "patient", "a"),
        ("organizations", "org", "supplier", "a"),
        ("practitioners", "pra", "supplier", "b"),
        ("practitioners", "pra", "receiver", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, found):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"SupplyDelivery:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "SupplyDelivery", "include") == {world[found]}


async def test_charge_item_service_names_a_delivery(client, world):
    item = await create_charge_item(
        client,
        charge_item_body(service=[{"reference": f"SupplyDelivery/{world['a']}"}]),
    )
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "ChargeItem:service"}
    )
    assert _of_type(bundle, "ChargeItem", "include") == {item}

    chained = await client.get(
        f"{API}/charge-items/",
        params={"service:SupplyDelivery.status": "completed"},
    )
    assert chained.json()["total"] == 1, chained.text
    included = await client.get(
        f"{API}/charge-items/",
        params={"_id": str(item), "_include": "ChargeItem:service"},
    )
    assert _of_type(included.json(), "SupplyDelivery", "include") == {world["a"]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"SupplyDelivery/{world['a']}"}],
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
    for name in ("status", "identifier", "patient", "supplier", "receiver"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "completed"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "SD-A"})
    assert post.json()["total"] == 1
