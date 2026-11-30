"""FHIR R4 search over PaymentNotice (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/paymentnotice.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.payment_notice.support import (
    API,
    BASE,
    NOTICE_IDS,
    claim_body,
    claim_response_body,
    concept,
    create_claim,
    create_notice,
    create_organization,
    create_practitioner,
    create_response,
    notice_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/fm-status"
PAY = "urn:payment"


@pytest.fixture
async def world(client):
    """c  a draft notice with none of the optional elements
    a  active, created 2026-01-16, paid, for a Claim and its ClaimResponse, provider an
       organization
    b  cancelled, created 2026-03-01, cleared, for the ClaimResponse (as its request),
       provider a practitioner, logical response
    """
    w = {}
    w["org"] = await create_organization(client)
    w["pra"] = await create_practitioner(client)
    w["claim"] = await create_claim(client, claim_body())
    w["resp"] = await create_response(client, claim_response_body())
    w["c"] = await create_notice(
        client, notice_body(status="draft", created="2025-06-01")
    )
    w["a"] = await create_notice(
        client,
        notice_body(
            identifier=[{"system": NOTICE_IDS, "value": "PAY-A"}],
            paymentStatus=concept(PAY, "paid", "Paid in full"),
            request={"reference": f"Claim/{w['claim']}"},
            response={"reference": f"ClaimResponse/{w['resp']}"},
            provider={"reference": f"Organization/{w['org']}"},
        ),
    )
    w["b"] = await create_notice(
        client,
        notice_body(
            status="cancelled",
            created="2026-03-01",
            paymentStatus=concept(PAY, "cleared"),
            request={"reference": f"ClaimResponse/{w['resp']}"},
            response={"identifier": {"system": "urn:r", "value": "R-9"}},
            provider={"reference": f"Practitioner/{w['pra']}"},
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


# -- tokens and date ------------------------------------------------------------------------


async def test_identifier_and_payment_status(client, world):
    assert await _keys(client, world, identifier="PAY-A") == {"a"}
    assert await _keys(client, world, identifier=f"{NOTICE_IDS}|") == {"a"}
    assert await _keys(client, world, **{"payment-status": f"{PAY}|paid"}) == {"a"}
    assert await _keys(client, world, **{"payment-status": "paid,cleared"}) == {
        "a",
        "b",
    }
    assert await _keys(client, world, **{"payment-status:text": "paid"}) == {"a"}
    assert await _keys(client, world, **{"payment-status:not": "paid"}) == {"b", "c"}
    assert await _keys(client, world, **{"payment-status:missing": "true"}) == {"c"}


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


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-01-16", {"a"}),
        ("2026", {"a", "b"}),
        ("ge2026-02-01", {"b"}),
        ("lt2026-01-01", {"c"}),
    ],
)
async def test_created(client, world, value, expected):
    assert await _keys(client, world, created=value) == expected


# -- references -----------------------------------------------------------------------------


async def test_request_and_response_are_reference_any(client, world):
    claim, resp = f"Claim/{world['claim']}", f"ClaimResponse/{world['resp']}"
    assert await _keys(client, world, request=claim) == {"a"}
    assert await _keys(client, world, request=resp) == {"b"}
    assert await _keys(client, world, **{"request:Claim": str(world["claim"])}) == {"a"}
    assert await _keys(client, world, response=resp) == {"a"}
    assert await _keys(client, world, **{"response:identifier": "urn:r|R-9"}) == {"b"}
    assert await _keys(client, world, **{"request:missing": "true"}) == {"c"}
    # more than one target type, so a bare id is ambiguous
    assert await _status_code(client, request=str(world["claim"])) == 400


async def test_provider(client, world):
    assert await _keys(client, world, provider=f"Organization/{world['org']}") == {"a"}
    assert await _keys(
        client, world, **{"provider:Practitioner": str(world["pra"])}
    ) == {"b"}
    assert await _status_code(client, provider=str(world["org"])) == 400
    assert await _keys(client, world, **{"provider:missing": "true"}) == {"c"}


async def test_chaining(client, world):
    assert await _keys(client, world, **{"request:Claim.status": "active"}) == {"a"}
    assert await _keys(
        client, world, **{"response:ClaimResponse.status": "active"}
    ) == {"a"}
    assert await _keys(
        client, world, **{"provider:Organization._id": str(world["org"])}
    ) == {"a"}


@pytest.mark.parametrize(
    ("param", "rtype", "key"),
    [
        ("request", "Claim", "claim"),
        ("response", "ClaimResponse", "resp"),
        ("provider", "Organization", "org"),
    ],
)
async def test_include(client, world, param, rtype, key):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"PaymentNotice:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("organizations", "org", "provider", "a"),
        ("practitioners", "pra", "provider", "b"),
        ("claims", "claim", "request", "a"),
        ("claim-responses", "resp", "response", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"PaymentNotice:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "PaymentNotice", "include") == {world[expected]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"PaymentNotice/{world['a']}"}],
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
    by_status = await _search(
        client, {"_sort": "payment-status", "payment-status:missing": "false"}
    )
    assert [int(e["resource"]["id"]) for e in by_status["entry"]] == [
        world["b"],
        world["a"],
    ]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "PAY-A"})
    assert post.json()["total"] == 1
