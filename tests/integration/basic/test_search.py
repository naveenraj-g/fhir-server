"""FHIR R4 search over Basic (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/basic.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.basic.support import (
    API,
    BASE,
    CODE_SYSTEM,
    IDENTIFIER_SYSTEM,
    basic_body,
    code,
    create_basic,
    create_targets,
)

ALL = {"a", "b", "c"}


@pytest.fixture
async def world(client):
    """a  referral, created 2026-01-16, about the patient, authored by the practitioner
    b  consent, created 2026-05-02, about the organization, authored by the organization
    c  a text-only code, no date, no subject, no author, a logical subject is not used
    """
    w = await create_targets(client)
    patient = {"reference": f"Patient/{w['patient']}"}
    prac = {"reference": f"Practitioner/{w['practitioner']}"}
    org = {"reference": f"Organization/{w['organization']}"}
    w["a"] = await create_basic(
        client,
        basic_body(
            identifier=[{"system": IDENTIFIER_SYSTEM, "value": "A-1"}],
            code=code("referral", "Referral"),
            subject=patient,
            created="2026-01-16",
            author=prac,
        ),
    )
    w["b"] = await create_basic(
        client,
        basic_body(
            identifier=[{"system": IDENTIFIER_SYSTEM, "value": "B-1"}],
            code=code("consent"),
            subject=org,
            created="2026-05-02",
            author=org,
        ),
    )
    w["c"] = await create_basic(
        client,
        basic_body(
            code={"text": "Loose Note"},
            subject={"identifier": {"system": "urn:fhir-server:ids", "value": "X"}},
        ),
    )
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


# -- code / identifier / created -------------------------------------------------------------


async def test_code(client, world):
    assert await _keys(client, world, code="referral") == {"a"}
    assert await _keys(client, world, code=f"{CODE_SYSTEM}|consent") == {"b"}
    assert await _keys(client, world, code="http://other|consent") == set()
    assert await _keys(client, world, code="|consent") == set()
    assert await _keys(client, world, code=f"{CODE_SYSTEM}|") == {"a", "b"}
    assert await _keys(client, world, code="referral,consent") == {"a", "b"}
    assert await _keys(client, world, **{"code:not": "referral"}) == {"b", "c"}


async def test_code_text(client, world):
    assert await _keys(client, world, **{"code:text": "loose"}) == {"c"}
    assert await _keys(client, world, **{"code:text": "refer"}) == {"a"}


async def test_identifier(client, world):
    assert await _keys(client, world, identifier=f"{IDENTIFIER_SYSTEM}|A-1") == {"a"}
    assert await _keys(client, world, identifier="B-1") == {"b"}
    assert await _keys(client, world, identifier="|A-1") == set()
    assert await _keys(client, world, **{"identifier:missing": "true"}) == {"c"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-01-16", {"a"}),
        ("2026-01", {"a"}),
        ("2026", {"a", "b"}),
        ("ge2026-02-01", {"b"}),
        ("lt2026-02-01", {"a"}),
        ("gt2026-05-02", set()),
        ("ne2026-01-16", {"b"}),
        ("sa2026-01-16", {"b"}),
        ("eb2026-05-02", {"a"}),
    ],
)
async def test_created(client, world, value, expected):
    assert await _keys(client, world, created=value) == expected


async def test_created_missing(client, world):
    assert await _keys(client, world, **{"created:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"created:missing": "false"}) == {"a", "b"}


# -- references -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("param", "rtype", "target", "expected"),
    [
        ("author", "Practitioner", "practitioner", {"a"}),
        ("author", "Organization", "organization", {"b"}),
        ("subject", "Patient", "patient", {"a"}),
        ("subject", "Organization", "organization", {"b"}),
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
    # `b`'s subject is an Organization: it counts as having no patient
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"b", "c"}


async def test_bare_ids(client, world):
    # author has several target types, and subject is Reference(Any)
    assert await _status_code(client, author=str(world["practitioner"])) == 400
    assert await _status_code(client, subject=str(world["patient"])) == 400


async def test_missing_reference(client, world):
    assert await _keys(client, world, **{"author:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"author:missing": "false"}) == {"a", "b"}
    assert await _keys(client, world, **{"subject:missing": "true"}) == set()
    assert await _keys(client, world, **{"subject:missing": "false"}) == ALL


async def test_identifier_modifier(client, world):
    value = "urn:fhir-server:ids|X"
    assert await _keys(client, world, **{"subject:identifier": value}) == {"c"}
    assert await _keys(client, world, **{"patient:identifier": value}) == set()


async def test_a_type_is_part_of_the_reference_match(client, world):
    wrong = f"Organization/{world['practitioner']}"
    assert await _keys(client, world, author=wrong) == set()
    assert await _keys(client, world, subject=wrong) == set()


# -- _include / _revinclude --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("param", "rtype", "target", "basic"),
    [
        ("author", "Practitioner", "practitioner", "a"),
        ("author", "Organization", "organization", "b"),
        ("subject", "Patient", "patient", "a"),
        ("subject", "Organization", "organization", "b"),
        ("patient", "Patient", "patient", "a"),
    ],
)
async def test_include(client, world, param, rtype, target, basic):
    bundle = await _search(
        client, {"_id": str(world[basic]), "_include": f"Basic:{param}"}
    )
    assert world[target] in _of_type(bundle, rtype, "include")


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("practitioners", "practitioner", "author", {"a"}),
        ("organizations", "organization", "author", {"b"}),
        ("patients", "patient", "subject", {"a"}),
        ("patients", "patient", "patient", {"a"}),
    ],
)
async def test_revinclude(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"Basic:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Basic", "include") == {world[k] for k in expected}


async def test_entry_full_url_uses_the_route(client, world):
    bundle = await _search(client, {"_id": str(world["a"])})
    assert bundle["entry"][0]["fullUrl"].endswith(f"/basics/{world['a']}")


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Basic/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Practitioner/{world['practitioner']}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


# -- result parameters / handling --------------------------------------------------------------


async def test_sort_count_and_handling(client, world):
    for name in ("author", "code", "created", "identifier", "subject"):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"author:exact": "x"}) == 400
    post = await client.post(
        BASE + "/_search", data={"author": f"Practitioner/{world['practitioner']}"}
    )
    assert post.json()["total"] == 1
