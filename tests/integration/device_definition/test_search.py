"""FHIR R4 search over DeviceDefinition (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/devicedefinition.html#search).

R4 defines three parameters - `identifier`, `type` and `parent` - so: one block per parameter,
then chaining, `_include` / `_revinclude`, result parameters and handling.
"""

import pytest

from tests.integration.device_definition.support import (
    API,
    BASE,
    DEFINITION_IDS,
    concept,
    create_definition,
    definition_body,
)

ALL = {"a", "b", "c", "d"}
SNOMED = "https://fhir-server.dev/fhir/CodeSystem/device-kind"


@pytest.fixture
async def world(client):
    """a  "Infusion pump" (code 705428008), identifier DD-A, no parent
    b  a text-only type "Syringe driver", identifier DD-B, part of a
    c  nothing but the resource itself
    d  type "Glucometer" (code 337414009, display Glucometer), part of a device that is
       known only by its identifier
    """
    w = {}
    w["a"] = await create_definition(
        client,
        definition_body(
            identifier=[{"system": DEFINITION_IDS, "value": "DD-A"}],
            type=concept(SNOMED, "705428008", "Infusion pump"),
            modelNumber="IP-200",
        ),
    )
    w["b"] = await create_definition(
        client,
        definition_body(
            identifier=[
                {
                    "system": DEFINITION_IDS,
                    "value": "DD-B",
                    "type": concept(
                        "http://terminology.hl7.org/CodeSystem/v2-0203", "PLAC"
                    ),
                }
            ],
            type={"text": "Syringe driver"},
            parentDevice={"reference": f"DeviceDefinition/{w['a']}"},
        ),
    )
    w["c"] = await create_definition(client, definition_body())
    w["d"] = await create_definition(
        client,
        definition_body(
            type=concept(SNOMED, "337414009", "Glucometer"),
            parentDevice={"identifier": {"system": "urn:d", "value": "X-1"}},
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


async def _status(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).status_code


# -- identifier -----------------------------------------------------------------------------


async def test_identifier(client, world):
    assert await _keys(client, world, identifier="DD-A") == {"a"}
    assert await _keys(client, world, identifier=f"{DEFINITION_IDS}|DD-B") == {"b"}
    assert await _keys(client, world, identifier=f"{DEFINITION_IDS}|") == {"a", "b"}
    assert await _keys(client, world, identifier="urn:other|DD-A") == set()
    assert await _keys(client, world, **{"identifier:not": "DD-A"}) == {"b", "c", "d"}
    assert await _keys(client, world, **{"identifier:missing": "true"}) == {"c", "d"}
    of_type = "http://terminology.hl7.org/CodeSystem/v2-0203|PLAC|DD-B"
    assert await _keys(client, world, **{"identifier:of-type": of_type}) == {"b"}


# -- type -----------------------------------------------------------------------------------


async def test_type(client, world):
    assert await _keys(client, world, type="705428008") == {"a"}
    assert await _keys(client, world, type=f"{SNOMED}|337414009") == {"d"}
    assert await _keys(client, world, type=f"{SNOMED}|") == {"a", "d"}
    assert await _keys(client, world, type="705428008,337414009") == {"a", "d"}
    assert await _keys(client, world, type="urn:other|705428008") == set()
    assert await _keys(client, world, **{"type:not": "705428008"}) == {"b", "c", "d"}
    assert await _keys(client, world, **{"type:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"type:missing": "false"}) == {"a", "b", "d"}


async def test_type_text(client, world):
    # a CodeableConcept's `text`, and a coding's display, are what `:text` reads
    assert await _keys(client, world, **{"type:text": "syringe"}) == {"b"}
    assert await _keys(client, world, **{"type:text": "gluco"}) == {"d"}
    assert await _keys(client, world, **{"type:text": "pump"}) == set()  # starts-with


# -- parent ---------------------------------------------------------------------------------


async def test_parent_by_reference(client, world):
    a = world["a"]
    assert await _keys(client, world, parent=f"DeviceDefinition/{a}") == {"b"}
    assert await _keys(client, world, parent=str(a)) == {
        "b"
    }  # one target: a bare id works
    assert await _keys(client, world, **{"parent:DeviceDefinition": str(a)}) == {"b"}
    assert await _keys(client, world, parent=f"DeviceDefinition/{world['c']}") == set()
    assert await _keys(
        client, world, parent=f"DeviceDefinition/{a},DeviceDefinition/{world['c']}"
    ) == {"b"}


async def test_parent_other_types_and_modifiers(client, world):
    assert await _status(client, parent="Device/1") == 200  # matches nothing
    assert await _keys(client, world, parent="Device/1") == set()
    assert await _status(client, **{"parent:Patient": "1"}) == 400  # not a target
    assert await _keys(client, world, **{"parent:missing": "true"}) == {"a", "c"}
    assert await _keys(client, world, **{"parent:missing": "false"}) == {"b", "d"}
    assert await _keys(client, world, **{"parent:identifier": "urn:d|X-1"}) == {"d"}
    assert await _keys(client, world, **{"parent:identifier": "urn:d|X-2"}) == set()


async def test_parent_chains_through_the_parent(client, world):
    assert await _keys(client, world, **{"parent.type": "705428008"}) == {"b"}
    assert await _keys(client, world, **{"parent.identifier": "DD-A"}) == {"b"}
    assert await _keys(client, world, **{"parent.type": "337414009"}) == set()
    # a second hop: the parent of a's child is none, so nothing is two levels down
    assert await _keys(client, world, **{"parent.parent:missing": "false"}) == set()
    assert await _status(client, **{"parent:Device.status": "x"}) == 400


async def test_include_and_revinclude_parent(client, world):
    a, b = world["a"], world["b"]
    bundle = await _search(
        client, {"_id": str(b), "_include": "DeviceDefinition:parent"}
    )
    modes = {int(e["resource"]["id"]): e["search"]["mode"] for e in bundle["entry"]}
    assert modes == {b: "match", a: "include"}
    reverse = await _search(
        client, {"_id": str(a), "_revinclude": "DeviceDefinition:parent"}
    )
    modes = {int(e["resource"]["id"]): e["search"]["mode"] for e in reverse["entry"]}
    assert modes == {a: "match", b: "include"}


async def test_revinclude_charge_item_definition_instance(client, world):
    """A ChargeItemDefinition can name a DeviceDefinition as its `instance`."""
    a = world["a"]
    definition = await client.post(
        f"{API}/charge-item-definitions/",
        json={
            "resourceType": "ChargeItemDefinition",
            "status": "active",
            "instance": [{"reference": f"DeviceDefinition/{a}"}],
        },
    )
    assert definition.status_code == 201, definition.text
    bundle = await _search(
        client, {"_id": str(a), "_revinclude": "ChargeItemDefinition:instance"}
    )
    included = [
        (e["resource"]["resourceType"], e["resource"]["id"])
        for e in bundle["entry"]
        if e["search"]["mode"] == "include"
    ]
    assert included == [("ChargeItemDefinition", definition.json()["id"])]


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"DeviceDefinition/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"display": "Pharmacist"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert {
        e["resource"]["resourceType"]
        for e in bundle["entry"]
        if e["search"]["mode"] == "include"
    } == {"Provenance"}


# -- elements with no search parameter ------------------------------------------------------


async def test_unsearched_elements_are_unknown_parameters(client, world):
    for name in ("modelNumber", "manufacturer", "model", "device-name", "owner", "url"):
        # ignored: R4 defines no search parameter for it
        assert await _keys(client, world, **{name: "IP-200"}) == ALL, name
    strict = await client.get(
        BASE + "/",
        params={"modelNumber": "IP-200"},
        headers={"Prefer": "handling=strict"},
    )
    assert strict.status_code == 400


# -- common parameters, result parameters and handling --------------------------------------


async def test_id_and_last_updated(client, world):
    assert await _keys(client, world, _id=str(world["b"])) == {"b"}
    assert await _keys(client, world, **{"_id:not": str(world["b"])}) == {"a", "c", "d"}
    assert await _keys(client, world, _lastUpdated="ge2020-01-01") == ALL
    assert await _keys(client, world, _lastUpdated="lt2020-01-01") == set()


async def test_sort_count_and_handling(client, world):
    newest = await _search(client, {"_sort": "-_id"})
    ids = [int(e["resource"]["id"]) for e in newest["entry"]]
    assert ids == sorted(world.values(), reverse=True)
    typed = await _search(client, {"_sort": "type", "type:missing": "false"})
    assert int(typed["entry"][0]["resource"]["id"]) == world["d"]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 4
    assert await _keys(client, world, type="705428008", identifier="DD-B") == set()
    assert await _status(client, **{"type:exact": "x"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "DD-A"})
    assert post.json()["total"] == 1
