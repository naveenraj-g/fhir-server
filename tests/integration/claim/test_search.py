"""FHIR R4 search over Claim (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/claim.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.claim.support import (
    API,
    BASE,
    CLAIM_IDS,
    claim_body,
    concept,
    create_claim,
    create_device,
    create_encounter,
    create_location,
    create_organization,
    create_patient,
    create_practitioner,
    encounter_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/fm-status"
USE = "http://hl7.org/fhir/claim-use"


@pytest.fixture
async def world(client):
    """c  a minimal draft predetermination, created 2025-12-01, external patient
    a  active claim for patient p1: identifier CLM-A, entered by and paid to the practitioner,
       provided and insured by the organization at the location, care team practitioner, one item
       with an encounter and a UDI device d1, a detail with device d2 and a sub-detail with d3,
       a procedure with d4
    b  cancelled preauthorization for patient p2, stat priority, provided by the practitioner,
       paid to the patient, with a logical facility, created 2026-03-05
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["pr"] = await create_practitioner(client)
    w["org"] = await create_organization(client, name="Claim Org")
    w["loc"] = await create_location(client)
    w["enc"] = await create_encounter(
        client, encounter_body(subject={"reference": f"Patient/{w['p1']}"})
    )
    for key in ("d1", "d2", "d3", "d4"):
        w[key] = await create_device(client)

    def device(key):
        return [{"reference": f"Device/{w[key]}"}]

    practitioner = {"reference": f"Practitioner/{w['pr']}"}
    organization = {"reference": f"Organization/{w['org']}"}
    service = {"text": "x"}
    w["c"] = await create_claim(
        client,
        claim_body(status="draft", use="predetermination", created="2025-12-01"),
    )
    w["a"] = await create_claim(
        client,
        claim_body(
            identifier=[{"system": CLAIM_IDS, "value": "CLM-A"}],
            patient={"reference": f"Patient/{w['p1']}"},
            enterer=practitioner,
            provider=organization,
            insurer=organization,
            facility={"reference": f"Location/{w['loc']}"},
            payee={"type": {"text": "t"}, "party": practitioner},
            careTeam=[{"sequence": 1, "provider": practitioner}],
            procedure=[
                {
                    "sequence": 1,
                    "procedureCodeableConcept": service,
                    "udi": device("d4"),
                }
            ],
            item=[
                {
                    "sequence": 1,
                    "productOrService": service,
                    "encounter": [{"reference": f"Encounter/{w['enc']}"}],
                    "udi": device("d1"),
                    "detail": [
                        {
                            "sequence": 1,
                            "productOrService": service,
                            "udi": device("d2"),
                            "subDetail": [
                                {
                                    "sequence": 1,
                                    "productOrService": service,
                                    "udi": device("d3"),
                                }
                            ],
                        }
                    ],
                }
            ],
        ),
    )
    p2 = {"reference": f"Patient/{w['p2']}"}
    w["b"] = await create_claim(
        client,
        claim_body(
            status="cancelled",
            use="preauthorization",
            created="2026-03-05",
            priority=concept("urn:priority", "stat", "Immediately"),
            patient=p2,
            provider=practitioner,
            payee={"type": {"text": "t"}, "party": p2},
            facility={"identifier": {"system": "urn:f", "value": "F-9"}},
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


async def _status(client, **params) -> int:
    return (await client.get(BASE + "/", params=params)).status_code


# -- codes, date, tokens --------------------------------------------------------------------


async def test_status_and_use(client, world):
    assert await _keys(client, world, status="active") == {"a"}
    assert await _keys(client, world, status=f"{STATUS}|cancelled") == {"b"}
    assert await _keys(client, world, status="|active") == set()
    assert await _keys(client, world, status="broken") == set()
    assert await _keys(client, world, **{"status:not": "active"}) == {"b", "c"}
    assert await _keys(client, world, use="claim") == {"a"}
    assert await _keys(client, world, use=f"{USE}|preauthorization") == {"b"}
    assert await _keys(client, world, use=f"{STATUS}|claim") == set()
    assert await _keys(client, world, use="claim,predetermination") == {"a", "c"}


async def test_created_identifier_priority(client, world):
    assert await _keys(client, world, created="2026-01-16") == {"a"}
    assert await _keys(client, world, created="lt2026") == {"c"}
    assert await _keys(client, world, created="ge2026-03-01") == {"b"}
    assert await _keys(client, world, identifier="CLM-A") == {"a"}
    assert await _keys(client, world, identifier=f"{CLAIM_IDS}|") == {"a"}
    assert await _keys(client, world, **{"identifier:missing": "true"}) == {"b", "c"}
    assert await _keys(client, world, priority="urn:priority|stat") == {"b"}
    assert await _keys(client, world, priority="normal") == {"a", "c"}
    assert await _keys(client, world, **{"priority:text": "immed"}) == {"b"}


# -- references -----------------------------------------------------------------------------


async def test_column_references(client, world):
    practitioner = f"Practitioner/{world['pr']}"
    organization = f"Organization/{world['org']}"
    assert await _keys(client, world, patient=str(world["p1"])) == {"a"}
    assert await _keys(client, world, enterer=practitioner) == {"a"}
    assert await _keys(client, world, provider=organization) == {"a"}
    assert await _keys(client, world, provider=practitioner) == {"b"}
    assert await _keys(client, world, insurer=str(world["org"])) == {"a"}
    assert await _keys(client, world, facility=str(world["loc"])) == {"a"}
    assert await _keys(client, world, **{"facility:identifier": "urn:f|F-9"}) == {"b"}
    assert await _keys(client, world, payee=practitioner) == {"a"}
    assert await _keys(client, world, payee=f"Patient/{world['p2']}") == {"b"}
    assert await _keys(client, world, **{"payee:missing": "true"}) == {"c"}
    assert await _status(client, provider=str(world["org"])) == 400  # ambiguous
    assert await _status(client, **{"enterer:Organization": "1"}) == 400


@pytest.mark.parametrize(
    ("param", "key"),
    [
        ("encounter", "enc"),
        ("item-udi", "d1"),
        ("detail-udi", "d2"),
        ("subdetail-udi", "d3"),
        ("procedure-udi", "d4"),
    ],
)
async def test_nested_references(client, world, param, key):
    assert await _keys(client, world, **{param: str(world[key])}) == {"a"}
    assert await _keys(client, world, **{f"{param}:missing": "true"}) == {"b", "c"}


async def test_udi_parameters_do_not_mix(client, world):
    # each level of the item tree has its own parameter
    assert await _keys(client, world, **{"item-udi": str(world["d2"])}) == set()
    assert await _keys(client, world, **{"detail-udi": str(world["d1"])}) == set()


async def test_care_team(client, world):
    practitioner = f"Practitioner/{world['pr']}"
    assert await _keys(client, world, **{"care-team": practitioner}) == {"a"}
    assert await _status(client, **{"care-team": str(world["pr"])}) == 400


async def test_chaining(client, world):
    assert await _keys(client, world, **{"patient._id": str(world["p2"])}) == {"b"}
    assert await _keys(client, world, **{"facility.name": "Claim"}) == {"a"}
    assert await _keys(client, world, **{"provider:Organization.name": "Claim"}) == {
        "a"
    }
    assert await _keys(client, world, **{"encounter._id": str(world["enc"])}) == {"a"}
    assert await _keys(client, world, **{"item-udi.status": "active"}) == {"a"}


@pytest.mark.parametrize(
    ("param", "rtype", "key"),
    [
        ("patient", "Patient", "p1"),
        ("enterer", "Practitioner", "pr"),
        ("provider", "Organization", "org"),
        ("insurer", "Organization", "org"),
        ("facility", "Location", "loc"),
        ("payee", "Practitioner", "pr"),
        ("care-team", "Practitioner", "pr"),
        ("encounter", "Encounter", "enc"),
        ("item-udi", "Device", "d1"),
        ("detail-udi", "Device", "d2"),
        ("subdetail-udi", "Device", "d3"),
        ("procedure-udi", "Device", "d4"),
    ],
)
async def test_include(client, world, param, rtype, key):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"Claim:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "p1", "patient", "a"),
        ("patients", "p2", "payee", "b"),
        ("practitioners", "pr", "enterer", "a"),
        ("practitioners", "pr", "provider", "b"),
        ("practitioners", "pr", "care-team", "a"),
        ("organizations", "org", "provider", "a"),
        ("organizations", "org", "insurer", "a"),
        ("locations", "loc", "facility", "a"),
        ("encounters", "enc", "encounter", "a"),
        ("devices", "d1", "item-udi", "a"),
        ("devices", "d3", "subdetail-udi", "a"),
        ("devices", "d4", "procedure-udi", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"Claim:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Claim", "include") == {world[expected]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Claim/{world['a']}"}],
            "recorded": "2026-01-16T00:00:00Z",
            "agent": [{"who": {"reference": f"Organization/{world['org']}"}}],
        },
    )
    assert provenance.status_code == 201, provenance.text
    bundle = await _search(
        client, {"_id": str(world["a"]), "_revinclude": "Provenance:target"}
    )
    assert _of_type(bundle, "Provenance", "include") == {int(provenance.json()["id"])}


# -- result parameters and handling ---------------------------------------------------------


async def test_sort_count_and_handling(client, world):
    bundle = await _search(client, {"_sort": "created"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["c"], world["a"], world["b"]]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, status="active", created="lt2026") == set()
    assert await _keys(client, world, colour="red") == ALL
    strict = await client.get(
        BASE + "/", params={"colour": "red"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400
    assert await _status(client, **{"use:exact": "claim"}) == 400
    post = await client.post(BASE + "/_search", data={"status": "draft"})
    assert post.json()["total"] == 1
