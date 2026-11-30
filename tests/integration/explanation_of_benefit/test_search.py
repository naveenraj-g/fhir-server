"""FHIR R4 search over ExplanationOfBenefit (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/explanationofbenefit.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.explanation_of_benefit.support import (
    API,
    BASE,
    EOB_IDS,
    claim_body,
    coverage_body,
    create_claim,
    create_coverage,
    create_device,
    create_encounter,
    create_eob,
    create_location,
    create_organization,
    create_patient,
    create_practitioner,
    encounter_body,
    eob_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/explanationofbenefit-status"


@pytest.fixture
async def world(client):
    """c  a minimal draft explanation of benefit, created 2025-12-01, external patient
    a  active record for patient p1: identifier EOB-A, for a claim and a coverage, entered by
       and paid to the practitioner, provided by the organization at the location, care team
       practitioner, one item with an encounter and a UDI device d1, a detail with device d2 and
       a sub-detail with d3, a procedure with d4, disposition "Settled in full"
    b  cancelled record for patient p2, provided by the practitioner, paid to the patient, with
       a logical facility and coverage, created 2026-03-05, disposition "Rejected"
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["pr"] = await create_practitioner(client)
    w["org"] = await create_organization(client, name="Benefit Org")
    w["loc"] = await create_location(client)
    w["enc"] = await create_encounter(
        client, encounter_body(subject={"reference": f"Patient/{w['p1']}"})
    )
    w["cov"] = await create_coverage(client, coverage_body())
    w["claim"] = await create_claim(
        client, claim_body(identifier=[{"system": "urn:claim", "value": "CLM-9"}])
    )
    for key in ("d1", "d2", "d3", "d4"):
        w[key] = await create_device(client)

    def device(key):
        return [{"reference": f"Device/{w[key]}"}]

    practitioner = {"reference": f"Practitioner/{w['pr']}"}
    organization = {"reference": f"Organization/{w['org']}"}
    service = {"text": "x"}
    w["c"] = await create_eob(client, eob_body(status="draft", created="2025-12-01"))
    w["a"] = await create_eob(
        client,
        eob_body(
            identifier=[{"system": EOB_IDS, "value": "EOB-A"}],
            patient={"reference": f"Patient/{w['p1']}"},
            claim={"reference": f"Claim/{w['claim']}"},
            insurance=[
                {"focal": True, "coverage": {"reference": f"Coverage/{w['cov']}"}}
            ],
            disposition="Settled in full",
            enterer=practitioner,
            provider=organization,
            facility={"reference": f"Location/{w['loc']}"},
            payee={"party": practitioner},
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
    w["b"] = await create_eob(
        client,
        eob_body(
            status="cancelled",
            created="2026-03-05",
            disposition="Rejected",
            patient=p2,
            provider=practitioner,
            payee={"party": p2},
            facility={"identifier": {"system": "urn:f", "value": "F-9"}},
            insurance=[
                {
                    "focal": True,
                    "coverage": {"identifier": {"system": "urn:cov", "value": "C-9"}},
                }
            ],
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


# -- plain values ---------------------------------------------------------------------------


async def test_identifier(client, world):
    assert await _keys(client, world, identifier="EOB-A") == {"a"}
    assert await _keys(client, world, identifier=f"{EOB_IDS}|") == {"a"}
    assert await _keys(client, world, **{"identifier:missing": "true"}) == {"b", "c"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("active", {"a"}),
        (f"{STATUS}|cancelled", {"b"}),
        ("urn:other|active", set()),
        ("nonsense", set()),
        ("draft,cancelled", {"b", "c"}),
    ],
)
async def test_status(client, world, value, expected):
    assert await _keys(client, world, status=value) == expected


async def test_created(client, world):
    assert await _keys(client, world, created="2026-01-16") == {"a"}
    assert await _keys(client, world, created="ge2026-02") == {"b"}
    assert await _keys(client, world, created="lt2026") == {"c"}


async def test_disposition(client, world):
    assert await _keys(client, world, disposition="settled") == {"a"}
    assert await _keys(client, world, **{"disposition:contains": "full"}) == {"a"}
    assert await _keys(client, world, **{"disposition:exact": "Rejected"}) == {"b"}
    assert await _keys(client, world, **{"disposition:exact": "rejected"}) == set()
    assert await _keys(client, world, **{"disposition:missing": "true"}) == {"c"}


# -- references -----------------------------------------------------------------------------


async def test_column_references(client, world):
    practitioner = f"Practitioner/{world['pr']}"
    organization = f"Organization/{world['org']}"
    assert await _keys(client, world, patient=str(world["p2"])) == {"b"}
    assert await _keys(client, world, claim=str(world["claim"])) == {"a"}
    assert await _keys(client, world, enterer=practitioner) == {"a"}
    assert await _keys(client, world, provider=organization) == {"a"}
    assert await _keys(client, world, provider=practitioner) == {"b"}
    assert await _keys(client, world, facility=str(world["loc"])) == {"a"}
    assert await _keys(client, world, **{"facility:identifier": "urn:f|F-9"}) == {"b"}
    assert await _keys(client, world, payee=practitioner) == {"a"}
    assert await _keys(client, world, payee=f"Patient/{world['p2']}") == {"b"}
    assert await _status_code(client, provider=str(world["org"])) == 400
    assert await _status_code(client, payee=str(world["p2"])) == 400


async def test_repeating_references(client, world):
    practitioner = f"Practitioner/{world['pr']}"
    assert await _keys(client, world, **{"care-team": practitioner}) == {"a"}
    assert await _keys(client, world, coverage=str(world["cov"])) == {"a"}
    assert await _keys(client, world, **{"coverage:identifier": "urn:cov|C-9"}) == {"b"}
    assert await _keys(client, world, encounter=str(world["enc"])) == {"a"}


@pytest.mark.parametrize(
    ("param", "key"),
    [
        ("item-udi", "d1"),
        ("detail-udi", "d2"),
        ("subdetail-udi", "d3"),
        ("procedure-udi", "d4"),
    ],
)
async def test_each_udi_level_has_its_own_parameter(client, world, param, key):
    assert await _keys(client, world, **{param: str(world[key])}) == {"a"}
    for other in {"d1", "d2", "d3", "d4"} - {key}:
        assert await _keys(client, world, **{param: str(world[other])}) == set()


async def test_chaining(client, world):
    assert await _keys(client, world, **{"patient._id": str(world["p2"])}) == {"b"}
    assert await _keys(client, world, **{"claim.identifier": "CLM-9"}) == {"a"}
    assert await _keys(client, world, **{"coverage._id": str(world["cov"])}) == {"a"}
    assert await _keys(client, world, **{"provider:Organization.name": "Benefit"}) == {
        "a"
    }


@pytest.mark.parametrize(
    ("param", "rtype", "key"),
    [
        ("patient", "Patient", "p1"),
        ("claim", "Claim", "claim"),
        ("coverage", "Coverage", "cov"),
        ("care-team", "Practitioner", "pr"),
        ("enterer", "Practitioner", "pr"),
        ("payee", "Practitioner", "pr"),
        ("provider", "Organization", "org"),
        ("facility", "Location", "loc"),
        ("encounter", "Encounter", "enc"),
        ("item-udi", "Device", "d1"),
        ("detail-udi", "Device", "d2"),
        ("subdetail-udi", "Device", "d3"),
        ("procedure-udi", "Device", "d4"),
    ],
)
async def test_include(client, world, param, rtype, key):
    bundle = await _search(
        client,
        {"_id": str(world["a"]), "_include": f"ExplanationOfBenefit:{param}"},
    )
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "p1", "patient", "a"),
        ("patients", "p2", "payee", "b"),
        ("claims", "claim", "claim", "a"),
        ("coverages", "cov", "coverage", "a"),
        ("practitioners", "pr", "care-team", "a"),
        ("practitioners", "pr", "enterer", "a"),
        ("practitioners", "pr", "provider", "b"),
        ("organizations", "org", "provider", "a"),
        ("locations", "loc", "facility", "a"),
        ("encounters", "enc", "encounter", "a"),
        ("devices", "d1", "item-udi", "a"),
        ("devices", "d4", "procedure-udi", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={
            "_id": str(world[key]),
            "_revinclude": f"ExplanationOfBenefit:{param}",
        },
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "ExplanationOfBenefit", "include") == {world[expected]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"ExplanationOfBenefit/{world['a']}"}],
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
    bundle = await _search(client, {"_sort": "-_id"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["b"], world["a"], world["c"]]
    by_created = await _search(client, {"_sort": "created"})
    assert [int(e["resource"]["id"]) for e in by_created["entry"]] == [
        world["c"],
        world["a"],
        world["b"],
    ]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _keys(client, world, use="claim") == ALL  # R4 defines no `use`
    assert await _status_code(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "EOB-A"})
    assert post.json()["total"] == 1
