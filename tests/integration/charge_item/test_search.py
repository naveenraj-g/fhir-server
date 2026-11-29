"""FHIR R4 search over ChargeItem (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/chargeitem.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.charge_item.support import (
    API,
    BASE,
    CHARGE_IDS,
    account_body,
    charge_item_body,
    concept,
    create_account,
    create_charge_item,
    create_encounter,
    create_observation,
    create_organization,
    create_patient,
    create_practitioner,
    encounter_body,
)

ALL = {"a", "b", "c"}
UCUM = "http://unitsofmeasure.org"
CURRENCY = "urn:iso:std:iso:4217"


@pytest.fixture
async def world(client):
    """c  a minimal charge item for an external patient
    a  consultation for patient p1 in an encounter on 2026-01-15, entered the same day by the
       practitioner who performed it for the organization (performing and requesting): quantity
       2 mg, factor 0.8, price 750 INR, placed on an account, for an observation
    b  for patient p2, period open from 2026-03-01 given as a Period, entered 2026-03-02 by the
       organization, quantity 10, factor 1.5, price 20 USD, a logical account
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["pr"] = await create_practitioner(client)
    w["org"] = await create_organization(client, name="Charge Org")
    w["enc"] = await create_encounter(
        client, encounter_body(subject={"reference": f"Patient/{w['p1']}"})
    )
    w["acc"] = await create_account(client, account_body(name="Ward account"))
    w["obs"] = await create_observation(client)
    w["c"] = await create_charge_item(client, charge_item_body())
    practitioner = {"reference": f"Practitioner/{w['pr']}"}
    organization = {"reference": f"Organization/{w['org']}"}
    w["a"] = await create_charge_item(
        client,
        charge_item_body(
            identifier=[{"system": CHARGE_IDS, "value": "CI-A"}],
            code=concept("urn:code", "CONS", "Consultation visit"),
            subject={"reference": f"Patient/{w['p1']}"},
            context={"reference": f"Encounter/{w['enc']}"},
            occurrenceDateTime="2026-01-15T10:00:00Z",
            enteredDate="2026-01-15",
            enterer=practitioner,
            performer=[
                {"function": concept("urn:fn", "primary"), "actor": practitioner}
            ],
            performingOrganization=organization,
            requestingOrganization=organization,
            quantity={"value": 2, "unit": "mg", "system": UCUM, "code": "mg"},
            factorOverride=0.8,
            priceOverride={"value": 750, "currency": "INR"},
            account=[{"reference": f"Account/{w['acc']}"}],
            service=[{"reference": f"Observation/{w['obs']}"}],
        ),
    )
    w["b"] = await create_charge_item(
        client,
        charge_item_body(
            subject={"reference": f"Patient/{w['p2']}"},
            occurrencePeriod={"start": "2026-03-01"},
            enteredDate="2026-03-02",
            enterer=organization,
            quantity={"value": 10},
            factorOverride=1.5,
            priceOverride={"value": 20, "currency": "USD"},
            account=[{"identifier": {"system": "urn:a", "value": "A-9"}}],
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


# -- tokens and dates -----------------------------------------------------------------------


async def test_identifier_code_function(client, world):
    assert await _keys(client, world, identifier="CI-A") == {"a"}
    assert await _keys(client, world, identifier=f"{CHARGE_IDS}|") == {"a"}
    assert await _keys(client, world, code="urn:code|CONS") == {"a"}
    assert await _keys(client, world, **{"code:text": "consultation"}) == ALL
    assert await _keys(client, world, **{"performer-function": "primary"}) == {"a"}


async def test_occurrence_and_entered_date(client, world):
    assert await _keys(client, world, occurrence="2026-01-15") == {"a"}
    assert await _keys(client, world, occurrence="gt2026-06-01") == {"b"}  # open ended
    assert await _keys(client, world, **{"occurrence:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"entered-date": "2026-01-15"}) == {"a"}
    assert await _keys(client, world, **{"entered-date": "ge2026-03"}) == {"b"}


async def test_status_is_not_a_search_parameter(client, world):
    # R4 defines none: it is ignored, or a 400 when the client asks for strict handling
    assert await _keys(client, world, status="billed") == ALL
    strict = await client.get(
        BASE + "/", params={"status": "billed"}, headers={"Prefer": "handling=strict"}
    )
    assert strict.status_code == 400


# -- number and quantity --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0.8", {"a"}),
        ("gt1", {"b"}),
        ("le0.8", {"a"}),
        ("ge0.8", {"a", "b"}),
    ],
)
async def test_factor_override(client, world, value, expected):
    assert await _keys(client, world, **{"factor-override": value}) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2", {"a"}),
        (f"2|{UCUM}|mg", {"a"}),
        (f"2|{UCUM}|g", set()),
        ("2||mg", {"a"}),
        ("gt5", {"b"}),
        ("le10", {"a", "b"}),
    ],
)
async def test_quantity(client, world, value, expected):
    assert await _keys(client, world, quantity=value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("750", {"a"}),
        (f"750|{CURRENCY}|INR", {"a"}),
        (f"750|{CURRENCY}|USD", set()),
        ("20||USD", {"b"}),
        ("gt100", {"a"}),
        ("lt100", {"b"}),
    ],
)
async def test_price_override(client, world, value, expected):
    assert await _keys(client, world, **{"price-override": value}) == expected


async def test_bad_number_and_quantity_are_400(client, world):
    assert await _status(client, **{"factor-override": "1|x"}) == 400
    assert await _status(client, quantity="lots") == 400
    assert await _status(client, **{"price-override": "cheap"}) == 400


# -- references -----------------------------------------------------------------------------


async def test_column_references(client, world):
    practitioner = f"Practitioner/{world['pr']}"
    organization = f"Organization/{world['org']}"
    assert await _keys(client, world, subject=f"Patient/{world['p1']}") == {"a"}
    assert await _keys(client, world, patient=str(world["p2"])) == {"b"}
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"c"}
    assert await _keys(client, world, context=f"Encounter/{world['enc']}") == {"a"}
    assert await _keys(client, world, enterer=practitioner) == {"a"}
    assert await _keys(client, world, enterer=organization) == {"b"}
    for name in ("performing-organization", "requesting-organization"):
        assert await _keys(client, world, **{name: str(world["org"])}) == {"a"}
    assert await _status(client, subject=str(world["p1"])) == 400  # ambiguous
    assert await _status(client, context=str(world["enc"])) == 400


async def test_repeating_references(client, world):
    practitioner = f"Practitioner/{world['pr']}"
    assert await _keys(client, world, account=str(world["acc"])) == {"a"}
    assert await _keys(client, world, **{"account:identifier": "urn:a|A-9"}) == {"b"}
    assert await _keys(client, world, **{"performer-actor": practitioner}) == {"a"}
    assert await _keys(client, world, service=f"Observation/{world['obs']}") == {"a"}
    assert await _status(client, service=str(world["obs"])) == 400


async def test_chaining(client, world):
    assert await _keys(client, world, **{"patient._id": str(world["p2"])}) == {"b"}
    assert await _keys(client, world, **{"account.name": "Ward"}) == {"a"}
    assert await _keys(client, world, **{"performing-organization.name": "Charge"}) == {
        "a"
    }
    assert await _keys(client, world, **{"service:Observation.code:text": "rate"}) == {
        "a"
    }


@pytest.mark.parametrize(
    ("param", "rtype", "key"),
    [
        ("patient", "Patient", "p1"),
        ("context", "Encounter", "enc"),
        ("enterer", "Practitioner", "pr"),
        ("performer-actor", "Practitioner", "pr"),
        ("performing-organization", "Organization", "org"),
        ("requesting-organization", "Organization", "org"),
        ("account", "Account", "acc"),
        ("service", "Observation", "obs"),
    ],
)
async def test_include(client, world, param, rtype, key):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"ChargeItem:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "p1", "patient", "a"),
        ("patients", "p2", "subject", "b"),
        ("encounters", "enc", "context", "a"),
        ("practitioners", "pr", "enterer", "a"),
        ("practitioners", "pr", "performer-actor", "a"),
        ("organizations", "org", "enterer", "b"),
        ("organizations", "org", "performing-organization", "a"),
        ("organizations", "org", "requesting-organization", "a"),
        ("accounts", "acc", "account", "a"),
        ("observations", "obs", "service", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"ChargeItem:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "ChargeItem", "include") == {world[expected]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"ChargeItem/{world['a']}"}],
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
    by_price = await _search(
        client, {"_sort": "price-override", "price-override": "gt0"}
    )
    assert [int(e["resource"]["id"]) for e in by_price["entry"]] == [
        world["b"],
        world["a"],
    ]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status(client, **{"quantity:exact": "2"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "CI-A"})
    assert post.json()["total"] == 1
