"""FHIR R4 search over Contract (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/contract.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.contract.support import (
    API,
    BASE,
    IDS,
    contract_body,
    create_contract,
    create_targets,
    signer,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/contract-status"


@pytest.fixture
async def world(client):
    """a  an executable contract about the patient and the organization, issued 2026-01-15, by
          the organization's authority, for the location, signed by the patient and the
          practitioner, from a definition and a url
    b  an executed contract about a practitioner, issued 2026-03-01, signed by the organization
    c  a bare policy contract
    """
    w = await create_targets(client)
    patient = {"reference": f"Patient/{w['patient']}"}
    prac = {"reference": f"Practitioner/{w['practitioner']}"}
    org = {"reference": f"Organization/{w['organization']}"}
    w["a"] = await create_contract(
        client,
        contract_body(
            identifier=[{"system": IDS, "value": "C-1"}],
            url="https://fhir-server.dev/contract/standard",
            instantiatesUri="https://fhir-server.dev/definitions/a",
            issued="2026-01-15T10:00:00Z",
            subject=[patient, org],
            authority=[org],
            domain=[{"reference": f"Location/{w['location']}"}],
            signer=[signer(patient), signer(prac)],
        ),
    )
    w["b"] = await create_contract(
        client,
        contract_body(
            status="executed",
            url="https://fhir-server.dev/other/b",
            issued="2026-03-01T09:00:00Z",
            subject=[prac],
            signer=[signer(org)],
        ),
    )
    w["c"] = await create_contract(client, contract_body(status="policy"))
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
        ("status", "executable", {"a"}),
        ("status", f"{STATUS}|executed", {"b"}),
        ("status", "urn:other|executable", set()),
        ("status", "nonsense", set()),
        ("status:not", "executable", {"b", "c"}),
        ("status", "executable,policy", {"a", "c"}),
        ("issued", "2026-01", {"a"}),
        ("issued", "ge2026-02-01", {"b"}),
        ("issued", "lt2026-02-01", {"a"}),
        ("issued:missing", "true", {"c"}),
        ("url", "https://fhir-server.dev/contract/standard", {"a"}),
        ("url:below", "https://fhir-server.dev", {"a", "b"}),
        ("url:above", "https://fhir-server.dev/other/b/v2", {"b"}),
        ("url:missing", "true", {"c"}),
        ("instantiates", "https://fhir-server.dev/definitions/a", {"a"}),
        ("instantiates:below", "https://fhir-server.dev/definitions", {"a"}),
        ("instantiates:missing", "true", {"b", "c"}),
        ("identifier", f"{IDS}|C-1", {"a"}),
        ("identifier", "|C-1", set()),  # `|code` means no system
        ("identifier", f"{IDS}|C-2", set()),
        ("identifier:missing", "true", {"b", "c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


@pytest.mark.parametrize(
    ("param", "rtype", "target", "expected"),
    [
        ("subject", "Patient", "patient", {"a"}),
        ("subject", "Organization", "organization", {"a"}),
        ("subject", "Practitioner", "practitioner", {"b"}),
        ("authority", "Organization", "organization", {"a"}),
        ("domain", "Location", "location", {"a"}),
        ("signer", "Patient", "patient", {"a"}),
        ("signer", "Practitioner", "practitioner", {"a"}),
        ("signer", "Organization", "organization", {"b"}),
    ],
)
async def test_references(client, world, param, rtype, target, expected):
    value = f"{rtype}/{world[target]}"
    assert await _keys(client, world, **{param: value}) == expected
    assert (
        await _keys(client, world, **{f"{param}:{rtype}": str(world[target])})
        == expected
    )
    chained = {f"{param}:{rtype}._id": str(world[target])}
    assert await _keys(client, world, **chained) == expected


async def test_patient_is_the_subject_narrowed_to_patients(client, world):
    assert await _keys(client, world, patient=str(world["patient"])) == {"a"}
    assert await _keys(client, world, patient=f"Patient/{world['patient']}") == {"a"}
    # b is about a practitioner and c has no subject
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"b", "c"}
    assert await _keys(client, world, **{"patient:missing": "false"}) == {"a"}


async def test_multi_target_references_reject_a_bare_id(client, world):
    for param in ("subject", "signer"):
        assert await _status_code(client, **{param: str(world["patient"])}) == 400, (
            param
        )
    # one target type: a bare id is fine
    assert await _keys(client, world, authority=str(world["organization"])) == {"a"}
    assert await _keys(client, world, domain=str(world["location"])) == {"a"}


async def test_missing_reference(client, world):
    assert await _keys(client, world, **{"subject:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"authority:missing": "true"}) == {"b", "c"}
    assert await _keys(client, world, **{"signer:missing": "false"}) == {"a", "b"}


async def test_a_type_is_part_of_the_reference_match(client, world):
    wrong = f"Organization/{world['practitioner']}"
    assert await _keys(client, world, subject=wrong) == set()


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("patient", "Patient", "patient"),
        ("subject", "Patient", "patient"),
        ("subject", "Organization", "organization"),
        ("authority", "Organization", "organization"),
        ("domain", "Location", "location"),
        ("signer", "Patient", "patient"),
        ("signer", "Practitioner", "practitioner"),
    ],
)
async def test_include(client, world, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"Contract:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "patient", "subject", {"a"}),
        ("patients", "patient", "patient", {"a"}),
        ("patients", "patient", "signer", {"a"}),
        ("practitioners", "practitioner", "signer", {"a"}),
        ("organizations", "organization", "authority", {"a"}),
        ("organizations", "organization", "signer", {"b"}),
        ("locations", "location", "domain", {"a"}),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"Contract:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Contract", "include") == {world[k] for k in expected}


async def test_entry_full_url_uses_the_route(client, world):
    bundle = await _search(client, {"_id": str(world["a"])})
    assert bundle["entry"][0]["fullUrl"].endswith(f"/contracts/{world['a']}")


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Contract/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Practitioner/{world['practitioner']}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


async def test_sort_count_and_handling(client, world):
    for name in (
        "authority",
        "domain",
        "identifier",
        "instantiates",
        "issued",
        "patient",
        "signer",
        "status",
        "subject",
        "url",
    ):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "executable"}) == 400
    post = await client.post(BASE + "/_search", data={"status": "executable"})
    assert post.json()["total"] == 1
