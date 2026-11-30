"""FHIR R4 search over Invoice (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/invoice.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.invoice.support import (
    API,
    BASE,
    INVOICE_IDS,
    account_body,
    concept,
    create_account,
    create_invoice,
    create_organization,
    create_patient,
    create_practitioner,
    invoice_body,
    money,
)

ALL = {"a", "b", "c"}
CURRENCY = "urn:iso:std:iso:4217"
STATUS = "http://hl7.org/fhir/invoice-status"


@pytest.fixture
async def world(client):
    """c  a minimal draft invoice
    a  issued on 2026-01-15 to patient p1 (subject and recipient) by the organization, on an
       account, with the practitioner as biller: net 750 INR, gross 885 INR
    b  balanced on 2026-03-02 for patient p2, billed to the organization, which also took part;
       net 20 USD, gross 24 USD, a logical account
    """
    w = {}
    w["p1"] = await create_patient(client)
    w["p2"] = await create_patient(client)
    w["pr"] = await create_practitioner(client)
    w["org"] = await create_organization(client, name="Billing Org")
    w["acc"] = await create_account(client, account_body(name="Ward account"))
    w["c"] = await create_invoice(client, invoice_body(status="draft"))
    organization = {"reference": f"Organization/{w['org']}"}
    patient = {"reference": f"Patient/{w['p1']}"}
    w["a"] = await create_invoice(
        client,
        invoice_body(
            identifier=[{"system": INVOICE_IDS, "value": "INV-A"}],
            type=concept("urn:type", "OP", "Outpatient bill"),
            subject=patient,
            recipient=patient,
            date="2026-01-15T10:00:00Z",
            participant=[
                {
                    "role": concept("urn:role", "biller"),
                    "actor": {"reference": f"Practitioner/{w['pr']}"},
                }
            ],
            issuer=organization,
            account={"reference": f"Account/{w['acc']}"},
            totalNet=money(750),
            totalGross=money(885),
        ),
    )
    w["b"] = await create_invoice(
        client,
        invoice_body(
            status="balanced",
            subject={"reference": f"Patient/{w['p2']}"},
            recipient=organization,
            date="2026-03-02",
            participant=[{"actor": organization}],
            account={"identifier": {"system": "urn:a", "value": "A-9"}},
            totalNet=money(20, "USD"),
            totalGross=money(24, "USD"),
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


# -- tokens and dates -----------------------------------------------------------------------


async def test_identifier_type_and_role(client, world):
    assert await _keys(client, world, identifier="INV-A") == {"a"}
    assert await _keys(client, world, identifier=f"{INVOICE_IDS}|") == {"a"}
    assert await _keys(client, world, type="urn:type|OP") == {"a"}
    assert await _keys(client, world, **{"type:text": "outpatient"}) == {"a"}
    assert await _keys(client, world, **{"participant-role": "biller"}) == {"a"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("issued", {"a"}),
        (f"{STATUS}|balanced", {"b"}),
        ("urn:other|issued", set()),
        ("|issued", set()),
        ("nonsense", set()),
        ("draft,balanced", {"b", "c"}),
    ],
)
async def test_status(client, world, value, expected):
    assert await _keys(client, world, status=value) == expected


async def test_status_not(client, world):
    assert await _keys(client, world, **{"status:not": "draft"}) == {"a", "b"}


async def test_date(client, world):
    assert await _keys(client, world, date="2026-01-15") == {"a"}
    assert await _keys(client, world, date="ge2026-03") == {"b"}
    assert await _keys(client, world, **{"date:missing": "true"}) == {"c"}


# -- money ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("param", "value", "expected"),
    [
        ("totalnet", "750", {"a"}),
        ("totalnet", f"750|{CURRENCY}|INR", {"a"}),
        ("totalnet", f"750|{CURRENCY}|USD", set()),
        ("totalnet", "20||USD", {"b"}),
        ("totalnet", "gt100", {"a"}),
        ("totalgross", "885", {"a"}),
        ("totalgross", "lt100", {"b"}),
        ("totalgross", "750", set()),
    ],
)
async def test_totals(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


async def test_bad_quantity_is_400(client, world):
    assert await _status_code(client, totalnet="cheap") == 400
    assert await _status_code(client, totalgross="lots") == 400


# -- references -----------------------------------------------------------------------------


async def test_references(client, world):
    organization = f"Organization/{world['org']}"
    assert await _keys(client, world, subject=f"Patient/{world['p1']}") == {"a"}
    assert await _keys(client, world, patient=str(world["p2"])) == {"b"}
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"c"}
    assert await _keys(client, world, recipient=organization) == {"b"}
    assert await _keys(client, world, issuer=str(world["org"])) == {"a"}
    assert await _keys(client, world, account=str(world["acc"])) == {"a"}
    assert await _keys(client, world, **{"account:identifier": "urn:a|A-9"}) == {"b"}
    assert await _keys(client, world, participant=f"Practitioner/{world['pr']}") == {
        "a"
    }
    assert await _keys(client, world, participant=organization) == {"b"}
    assert await _status_code(client, subject=str(world["p1"])) == 400  # ambiguous
    assert await _status_code(client, participant=str(world["pr"])) == 400


async def test_chaining(client, world):
    assert await _keys(client, world, **{"patient._id": str(world["p2"])}) == {"b"}
    assert await _keys(client, world, **{"account.name": "Ward"}) == {"a"}
    assert await _keys(client, world, **{"issuer.name": "Billing"}) == {"a"}
    assert await _keys(
        client, world, **{"participant:Organization.name": "Billing"}
    ) == {"b"}


@pytest.mark.parametrize(
    ("param", "rtype", "key"),
    [
        ("patient", "Patient", "p1"),
        ("subject", "Patient", "p1"),
        ("recipient", "Patient", "p1"),
        ("issuer", "Organization", "org"),
        ("account", "Account", "acc"),
        ("participant", "Practitioner", "pr"),
    ],
)
async def test_include(client, world, param, rtype, key):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"Invoice:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "p1", "patient", "a"),
        ("patients", "p2", "subject", "b"),
        ("patients", "p1", "recipient", "a"),
        ("organizations", "org", "issuer", "a"),
        ("organizations", "org", "recipient", "b"),
        ("organizations", "org", "participant", "b"),
        ("practitioners", "pr", "participant", "a"),
        ("accounts", "acc", "account", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"Invoice:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Invoice", "include") == {world[expected]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Invoice/{world['a']}"}],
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
    by_total = await _search(client, {"_sort": "totalnet", "totalnet": "gt0"})
    assert [int(e["resource"]["id"]) for e in by_total["entry"]] == [
        world["b"],
        world["a"],
    ]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"totalnet:exact": "2"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "INV-A"})
    assert post.json()["total"] == 1
