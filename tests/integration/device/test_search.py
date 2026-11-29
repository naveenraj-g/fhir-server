"""FHIR R4 search over Device (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/device.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.device.support import (
    API,
    BASE,
    DEVICE_IDS,
    SCT,
    V2_0203,
    create_device,
    create_location,
    create_organization,
    create_patient,
    device_body,
)

ALL = {"a", "b", "c"}


@pytest.fixture
async def world(client):
    """a  everything: patient p1, owner, location, Acme pump with a UDI
    b  a Müller monitor of patient p2; logical owner; absolute url under another path
    c  an empty device
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["org"] = await create_organization(client, name="Device Org")
    w["loc"] = await create_location(client)
    w["a"] = await create_device(
        client,
        device_body(
            identifier=[
                {
                    "system": DEVICE_IDS,
                    "value": "A-1",
                    "type": {
                        "coding": [{"system": V2_0203, "code": "FILL"}],
                        "text": "Asset tag",
                    },
                }
            ],
            status="active",
            manufacturer="Acme Medical",
            modelNumber="IP-200",
            deviceName=[{"name": "Ward pump", "type": "user-friendly-name"}],
            type={
                "coding": [
                    {"system": SCT, "code": "430033006", "display": "Syringe pump"}
                ],
                "text": "Infusion device",
            },
            udiCarrier=[
                {"deviceIdentifier": "0084", "carrierHRF": "(01)0084(17)281231"}
            ],
            url="https://fhir-server.dev/devices/pump-1",
            patient={"reference": f"Patient/{w['p1']}"},
            owner={"reference": f"Organization/{w['org']}"},
            location={"reference": f"Location/{w['loc']}"},
        ),
    )
    w["b"] = await create_device(
        client,
        device_body(
            identifier=[{"system": DEVICE_IDS, "value": "B-1"}],
            status="entered-in-error",
            manufacturer="Müller GmbH",
            modelNumber="MON-9",
            deviceName=[{"name": "Bedside monitor", "type": "model-name"}],
            udiCarrier=[{"deviceIdentifier": "9999"}],
            url="https://fhir-server.dev/other/monitor",
            patient={"reference": f"Patient/{w['p2']}"},
            owner={"identifier": {"system": "urn:o", "value": "O-9"}},
        ),
    )
    w["c"] = await create_device(client, device_body())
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


# -- tokens ---------------------------------------------------------------------------------


async def test_status(client, world):
    assert await _keys(client, world, status="active") == {"a"}
    assert await _keys(client, world, status="entered-in-error") == {"b"}
    system = "http://hl7.org/fhir/device-status"
    assert await _keys(client, world, status=f"{system}|active") == {"a"}
    assert await _keys(client, world, status="urn:x|active") == set()
    assert await _keys(client, world, status="|active") == set()
    assert await _keys(client, world, status="broken") == set()
    assert await _keys(client, world, **{"status:not": "active"}) == {"b", "c"}
    assert await _keys(client, world, **{"status:missing": "true"}) == {"c"}


async def test_type(client, world):
    assert await _keys(client, world, type="430033006") == {"a"}
    assert await _keys(client, world, type=f"{SCT}|430033006") == {"a"}
    assert await _keys(client, world, type="urn:x|430033006") == set()
    assert await _keys(client, world, **{"type:text": "infusion"}) == {"a"}
    assert await _keys(client, world, **{"type:text": "syringe"}) == {"a"}
    assert await _keys(client, world, **{"type:not": "430033006"}) == {"b", "c"}
    assert await _keys(client, world, **{"type:missing": "false"}) == {"a"}


async def test_identifier(client, world):
    assert await _keys(client, world, identifier="A-1") == {"a"}
    assert await _keys(client, world, identifier=f"{DEVICE_IDS}|") == {"a", "b"}
    of_type = f"{V2_0203}|FILL|A-1"
    assert await _keys(client, world, **{"identifier:of-type": of_type}) == {"a"}
    assert await _keys(client, world, **{"identifier:text": "asset"}) == {"a"}
    assert await _keys(client, world, **{"identifier:missing": "true"}) == {"c"}


# -- strings and uri ------------------------------------------------------------------------


async def test_manufacturer(client, world):
    assert await _keys(client, world, manufacturer="acme") == {"a"}
    assert await _keys(client, world, manufacturer="medical") == set()  # starts-with
    assert await _keys(client, world, **{"manufacturer:contains": "medical"}) == {"a"}
    assert await _keys(client, world, manufacturer="muller") == {"b"}  # accents
    assert await _keys(client, world, **{"manufacturer:exact": "muller"}) == set()
    assert await _keys(client, world, **{"manufacturer:missing": "true"}) == {"c"}


async def test_model(client, world):
    assert await _keys(client, world, model="ip-2") == {"a"}
    assert await _keys(client, world, **{"model:exact": "IP-200"}) == {"a"}
    assert await _keys(client, world, **{"model:missing": "false"}) == {"a", "b"}


@pytest.mark.parametrize(
    "value",
    ["ward", "syringe", "infusion"],  # deviceName.name, type.coding.display, type.text
)
async def test_device_name_reads_all_three_places(client, world, value):
    assert await _keys(client, world, **{"device-name": value}) == {"a"}


async def test_device_name_modifiers(client, world):
    assert await _keys(client, world, **{"device-name": "pump"}) == set()
    assert await _keys(client, world, **{"device-name:contains": "pump"}) == {"a"}
    exact = {"device-name:exact": "Bedside monitor"}
    assert await _keys(client, world, **exact) == {"b"}
    assert await _keys(client, world, **{"device-name:missing": "true"}) == {"c"}


async def test_udi(client, world):
    assert await _keys(client, world, **{"udi-di": "0084"}) == {"a"}
    assert await _keys(client, world, **{"udi-carrier": "(01)0084"}) == {"a"}
    assert await _keys(client, world, **{"udi-carrier:contains": "281231"}) == {"a"}
    # b's UDI entry has a device identifier but no carrier string
    assert await _keys(client, world, **{"udi-carrier:missing": "true"}) == {"b", "c"}
    assert await _keys(client, world, **{"udi-di:missing": "true"}) == {"c"}


async def test_url(client, world):
    url = "https://fhir-server.dev/devices/pump-1"
    assert await _keys(client, world, url=url) == {"a"}
    assert await _keys(client, world, url=url.upper()) == set()
    below = {"url:below": "https://fhir-server.dev/devices"}
    assert await _keys(client, world, **below) == {"a"}
    assert await _keys(client, world, **{"url:above": url + "/x"}) == {"a"}
    assert await _keys(client, world, **{"url:missing": "true"}) == {"c"}


# -- references -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("param", "key", "rtype"),
    [
        ("patient", "p1", "Patient"),
        ("organization", "org", "Organization"),
        ("location", "loc", "Location"),
    ],
)
async def test_reference_forms(client, world, param, key, rtype):
    target = world[key]
    for value in (str(target), f"{rtype}/{target}"):
        assert await _keys(client, world, **{param: value}) == {"a"}
    assert await _keys(client, world, **{f"{param}:{rtype}": str(target)}) == {"a"}
    assert await _keys(client, world, **{param: "999999"}) == set()
    assert "c" in await _keys(client, world, **{f"{param}:missing": "true"})


async def test_logical_owner(client, world):
    found = await _keys(client, world, **{"organization:identifier": "urn:o|O-9"})
    assert found == {"b"}
    # a logical reference counts as present
    missing = await _keys(client, world, **{"organization:missing": "true"})
    assert missing == {"c"}


async def test_wrong_target_type_is_400(client, world):
    assert await _status(client, **{"patient:Group": "1"}) == 400


async def test_chaining(client, world):
    assert await _keys(client, world, **{"organization.name": "Device Org"}) == {"a"}
    assert await _keys(client, world, **{"patient._id": str(world["p2"])}) == {"b"}
    assert await _keys(client, world, **{"location._id": str(world["loc"])}) == {"a"}


@pytest.mark.parametrize(
    ("include", "rtype", "key"),
    [
        ("Device:patient", "Patient", "p1"),
        ("Device:organization", "Organization", "org"),
        ("Device:location", "Location", "loc"),
    ],
)
async def test_include(client, world, include, rtype, key):
    bundle = await _search(client, {"_id": str(world["a"]), "_include": include})
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "param", "key"),
    [
        ("patients", "Device:patient", "p1"),
        ("organizations", "Device:organization", "org"),
        ("locations", "Device:location", "loc"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, param, key):
    resp = await client.get(
        f"{API}/{route}/", params={"_id": str(world[key]), "_revinclude": param}
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Device", "include") == {world["a"]}


async def test_other_resources_follow_a_device(client, world):
    """A Flag authored by the device and an Observation measured with it: chain, `_include` and
    `_revinclude` work from both sides."""
    flag = (
        await client.post(
            f"{API}/flags/",
            json={
                "status": "active",
                "code": {"text": "battery low"},
                "subject": {"reference": f"Patient/{world['p1']}"},
                "author": {"reference": f"Device/{world['a']}"},
            },
        )
    ).json()
    observation = (
        await client.post(
            f"{API}/observations/",
            json={
                "status": "final",
                "code": {"text": "rate"},
                "subject": {"reference": f"Device/{world['a']}"},
                "device": {"reference": f"Device/{world['a']}"},
            },
        )
    ).json()

    resp = await client.get(
        f"{API}/flags/",
        params={"author:Device.manufacturer": "acme", "_include": "Flag:author"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Flag", "match") == {int(flag["id"])}
    assert _of_type(resp.json(), "Device", "include") == {world["a"]}

    for param in ("device:Device.manufacturer", "subject:Device.model"):
        value = "acme" if "manufacturer" in param else "IP-200"
        found = await client.get(f"{API}/observations/", params={param: value})
        assert found.status_code == 200, found.text
        assert _of_type(found.json(), "Observation", "match") == {
            int(observation["id"])
        }
    included = await client.get(
        f"{API}/observations/", params={"_include": "Observation:device"}
    )
    assert _of_type(included.json(), "Device", "include") == {world["a"]}

    reverse = await _search(
        client,
        [
            ("_id", str(world["a"])),
            ("_revinclude", "Flag:author"),
            ("_revinclude", "Observation:device"),
        ],
    )
    assert _of_type(reverse, "Flag", "include") == {int(flag["id"])}
    assert _of_type(reverse, "Observation", "include") == {int(observation["id"])}


# -- result parameters and handling ---------------------------------------------------------


async def test_sort_count_total_summary(client, world):
    bundle = await _search(
        client, {"_sort": "manufacturer", "manufacturer:missing": "false"}
    )
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["a"], world["b"]]
    assert (await _search(client, {"_sort": "-device-name"}))["total"] == 3
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert any(link["relation"] == "next" for link in page["link"])
    assert "entry" not in await _search(client, {"_count": "0"})
    summary = await _search(client, {"_id": str(world["a"]), "_summary": "true"})
    resource = summary["entry"][0]["resource"]
    assert "udiCarrier" in resource and "manufacturer" not in resource


async def test_and_or(client, world):
    assert await _keys(client, world, manufacturer="acme,muller") == {"a", "b"}
    assert await _keys(client, world, manufacturer="acme", status="active") == {"a"}
    assert await _keys(client, world, manufacturer="acme", model="MON") == set()


async def test_unknown_parameter_and_bad_modifier(client, world):
    assert await _keys(client, world, colour="red") == ALL
    strict = await client.get(
        BASE + "/", params={"colour": "red"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400
    assert await _status(client, **{"status:exact": "active"}) == 400


async def test_post_search(client, world):
    resp = await client.post(BASE + "/_search", data={"model": "IP-200"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["total"] == 1
