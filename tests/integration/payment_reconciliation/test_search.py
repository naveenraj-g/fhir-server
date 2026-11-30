"""FHIR R4 search over PaymentReconciliation (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/paymentreconciliation.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.payment_reconciliation.support import (
    API,
    BASE,
    RECON_IDS,
    create_organization,
    create_practitioner,
    create_reconciliation,
    create_task,
    reconciliation_body,
    task_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/fm-status"
OUTCOME = "http://hl7.org/fhir/remittance-outcome"


@pytest.fixture
async def world(client):
    """c  a draft record with none of the optional elements
    a  active, created 2026-02-01, complete, "Payment issued", issued by the insurer for the
       task, requestor a practitioner
    b  cancelled, created 2026-03-01, partial, "Partly paid", logical issuer, requestor the
       insurer organization
    """
    w = {}
    w["org"] = await create_organization(client)
    w["pra"] = await create_practitioner(client)
    w["task"] = await create_task(client, task_body())
    w["c"] = await create_reconciliation(
        client, reconciliation_body(status="draft", created="2025-06-01")
    )
    w["a"] = await create_reconciliation(
        client,
        reconciliation_body(
            identifier=[{"system": RECON_IDS, "value": "RECON-A"}],
            outcome="complete",
            disposition="Payment issued",
            paymentIssuer={"reference": f"Organization/{w['org']}"},
            request={"reference": f"Task/{w['task']}"},
            requestor={"reference": f"Practitioner/{w['pra']}"},
        ),
    )
    w["b"] = await create_reconciliation(
        client,
        reconciliation_body(
            status="cancelled",
            created="2026-03-01",
            outcome="partial",
            disposition="Partly paid",
            paymentIssuer={"identifier": {"system": "urn:o", "value": "O-9"}},
            requestor={"reference": f"Organization/{w['org']}"},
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


async def test_identifier_and_disposition(client, world):
    assert await _keys(client, world, identifier="RECON-A") == {"a"}
    assert await _keys(client, world, identifier=f"{RECON_IDS}|") == {"a"}
    assert await _keys(client, world, disposition="pay") == {"a"}
    assert await _keys(client, world, **{"disposition:contains": "paid"}) == {"b"}
    assert await _keys(client, world, **{"disposition:exact": "Partly paid"}) == {"b"}
    assert await _keys(client, world, **{"disposition:missing": "true"}) == {"c"}


@pytest.mark.parametrize(
    ("param", "value", "expected"),
    [
        ("status", "active", {"a"}),
        ("status", f"{STATUS}|cancelled", {"b"}),
        ("status", "urn:other|active", set()),
        ("status", "nonsense", set()),
        ("status", "draft,cancelled", {"b", "c"}),
        ("outcome", "complete", {"a"}),
        ("outcome", f"{OUTCOME}|partial", {"b"}),
        ("outcome", "queued", set()),
        ("created", "2026-02-01", {"a"}),
        ("created", "2026", {"a", "b"}),
        ("created", "lt2026-01-01", {"c"}),
    ],
)
async def test_codes_and_date(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


# -- references -----------------------------------------------------------------------------


async def test_references(client, world):
    assert await _keys(client, world, **{"payment-issuer": str(world["org"])}) == {"a"}
    assert await _keys(client, world, **{"payment-issuer:identifier": "urn:o|O-9"}) == {
        "b"
    }
    assert await _keys(client, world, request=str(world["task"])) == {"a"}
    assert await _keys(client, world, requestor=f"Practitioner/{world['pra']}") == {"a"}
    assert await _keys(
        client, world, **{"requestor:Organization": str(world["org"])}
    ) == {"b"}
    # more than one target type, so a bare id is ambiguous
    assert await _status_code(client, requestor=str(world["org"])) == 400
    assert await _keys(client, world, **{"request:missing": "true"}) == {"b", "c"}


async def test_chaining(client, world):
    assert await _keys(client, world, **{"request.status": "draft"}) | await _keys(
        client, world, **{"request.status:not": "draft"}
    ) == {"a"}
    assert await _keys(client, world, **{"payment-issuer._id": str(world["org"])}) == {
        "a"
    }
    assert await _keys(
        client, world, **{"requestor:Organization._id": str(world["org"])}
    ) == {"b"}


@pytest.mark.parametrize(
    ("param", "rtype", "key"),
    [
        ("payment-issuer", "Organization", "org"),
        ("request", "Task", "task"),
        ("requestor", "Practitioner", "pra"),
    ],
)
async def test_include(client, world, param, rtype, key):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"PaymentReconciliation:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("organizations", "org", "payment-issuer", "a"),
        ("organizations", "org", "requestor", "b"),
        ("practitioners", "pra", "requestor", "a"),
        ("tasks", "task", "request", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={
            "_id": str(world[key]),
            "_revinclude": f"PaymentReconciliation:{param}",
        },
    )
    assert resp.status_code == 200, resp.text
    found = _of_type(resp.json(), "PaymentReconciliation", "include")
    assert found == {world[expected]}


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"PaymentReconciliation/{world['a']}"}],
            "recorded": "2026-02-03T00:00:00Z",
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
    by_text = await _search(
        client, {"_sort": "disposition", "disposition:missing": "false"}
    )
    assert [int(e["resource"]["id"]) for e in by_text["entry"]] == [
        world["b"],
        world["a"],
    ]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "active"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "RECON-A"})
    assert post.json()["total"] == 1
