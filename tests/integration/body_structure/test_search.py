"""FHIR R4 search over BodyStructure (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/bodystructure.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.body_structure.support import (
    API,
    BASE,
    BODY_IDS,
    SNOMED,
    body_structure_body,
    concept,
    create_body_structure,
    create_patient,
    create_practitioner,
)

ALL = {"a", "b", "c"}


@pytest.fixture
async def world(client):
    """a  a mass on the right upper arm of the patient, identifier BS-A
    b  a lesion, location given as text only
    c  nothing but the (external) patient
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["pra"] = await create_practitioner(client)
    w["a"] = await create_body_structure(
        client,
        body_structure_body(
            identifier=[{"system": BODY_IDS, "value": "BS-A"}],
            morphology=concept(SNOMED, "4147007", "Mass"),
            location=concept(SNOMED, "368209003", "Right upper arm"),
            patient={"reference": f"Patient/{w['pat']}"},
        ),
    )
    w["b"] = await create_body_structure(
        client,
        body_structure_body(
            morphology=concept(SNOMED, "52988006", "Lesion"),
            location={"text": "Left forearm"},
        ),
    )
    w["c"] = await create_body_structure(client, body_structure_body())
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
        ("identifier", "BS-A", {"a"}),
        ("identifier", f"{BODY_IDS}|", {"a"}),
        ("identifier:missing", "true", {"b", "c"}),
        ("morphology", "4147007", {"a"}),
        ("morphology", f"{SNOMED}|52988006", {"b"}),
        ("morphology", "urn:other|4147007", set()),
        ("morphology:not", "4147007", {"b", "c"}),
        ("morphology:text", "lesion", {"b"}),
        ("morphology:missing", "true", {"c"}),
        ("location", f"{SNOMED}|368209003", {"a"}),
        ("location", "4147007", set()),  # a morphology code is not a location
        ("location:text", "left", {"b"}),
        ("location:text", "right upper", {"a"}),
        ("location:missing", "false", {"a", "b"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


async def test_patient_and_chaining(client, world):
    assert await _keys(client, world, patient=str(world["pat"])) == {"a"}
    assert await _keys(client, world, patient=f"Patient/{world['pat']}") == {"a"}
    assert await _keys(client, world, **{"patient._id": str(world["pat"])}) == {"a"}
    assert await _keys(client, world, **{"patient:missing": "false"}) == ALL


async def test_include_patient(client, world):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": "BodyStructure:patient"}
    )
    assert _of_type(bundle, "Patient", "include") == {world["pat"]}


async def test_revinclude_from_patient(client, world):
    resp = await client.get(
        f"{API}/patients/",
        params={"_id": str(world["pat"]), "_revinclude": "BodyStructure:patient"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "BodyStructure", "include") == {world["a"]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"BodyStructure/{world['a']}"}],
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
    for name in ("identifier", "location", "morphology", "patient"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"patient:exact": "1"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "BS-A"})
    assert post.json()["total"] == 1
