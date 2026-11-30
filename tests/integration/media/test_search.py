"""FHIR R4 search over Media (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/media.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.media.support import (
    API,
    BASE,
    MEDIA_IDS,
    concept,
    create_encounter,
    create_impression,
    create_media,
    create_observation,
    create_organization,
    create_patient,
    create_practitioner,
    create_service_request,
    encounter_body,
    impression_body,
    media_body,
    observation_body,
    service_request_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/event-status"


@pytest.fixture
async def world(client):
    """c  an in-progress record with only a status and content
    a  completed image, created 2026-01-15, of the patient in the encounter, for the service
       request, operator the practitioner, with modality, view and body site
    b  stopped video, created over March 2026, of the organization's practitioner, operator the
       organization, logical subject device
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["enc"] = await create_encounter(client, encounter_body())
    w["pra"] = await create_practitioner(client)
    w["org"] = await create_organization(client)
    w["order"] = await create_service_request(client, service_request_body())
    w["c"] = await create_media(client, media_body(status="in-progress"))
    w["a"] = await create_media(
        client,
        media_body(
            identifier=[{"system": MEDIA_IDS, "value": "MEDIA-A"}],
            basedOn=[{"reference": f"ServiceRequest/{w['order']}"}],
            type=concept("urn:type", "image", "Image"),
            modality=concept("urn:modality", "camera"),
            view=concept("urn:view", "anterior"),
            bodySite=concept("urn:site", "forearm", "Forearm"),
            subject={"reference": f"Patient/{w['pat']}"},
            encounter={"reference": f"Encounter/{w['enc']}"},
            operator={"reference": f"Practitioner/{w['pra']}"},
            createdDateTime="2026-01-15T09:30:00Z",
        ),
    )
    w["b"] = await create_media(
        client,
        media_body(
            status="stopped",
            type=concept("urn:type", "video"),
            subject={"reference": f"Practitioner/{w['pra']}"},
            operator={"reference": f"Organization/{w['org']}"},
            createdPeriod={"start": "2026-03-01", "end": "2026-03-31"},
            device={"identifier": {"system": "urn:d", "value": "D-9"}},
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


@pytest.mark.parametrize(
    ("param", "value", "expected"),
    [
        ("identifier", "MEDIA-A", {"a"}),
        ("identifier", f"{MEDIA_IDS}|", {"a"}),
        ("status", "completed", {"a"}),
        ("status", f"{STATUS}|stopped", {"b"}),
        ("status", "urn:other|completed", set()),
        ("status", "nonsense", set()),
        ("status:not", "completed", {"b", "c"}),
        ("type", "urn:type|image", {"a"}),
        ("type", "image,video", {"a", "b"}),
        ("type:text", "image", {"a"}),
        ("modality", "camera", {"a"}),
        ("view", "urn:view|anterior", {"a"}),
        ("site", "forearm", {"a"}),
        ("site:missing", "true", {"b", "c"}),
        ("created", "2026-01-15", {"a"}),
        ("created", "2026-03", {"b"}),
        ("created", "2026", {"a", "b"}),
        ("created", "ge2026-02-01", {"b"}),
        ("created:missing", "true", {"c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


# -- references -----------------------------------------------------------------------------


async def test_references(client, world):
    assert await _keys(client, world, patient=str(world["pat"])) == {"a"}
    assert await _keys(client, world, subject=f"Patient/{world['pat']}") == {"a"}
    assert await _keys(
        client, world, **{"subject:Practitioner": str(world["pra"])}
    ) == {"b"}
    assert await _keys(client, world, encounter=str(world["enc"])) == {"a"}
    assert await _keys(client, world, operator=f"Practitioner/{world['pra']}") == {"a"}
    assert await _keys(client, world, operator=f"Organization/{world['org']}") == {"b"}
    assert await _keys(client, world, **{"device:identifier": "urn:d|D-9"}) == {"b"}
    assert await _keys(
        client, world, **{"based-on": f"ServiceRequest/{world['order']}"}
    ) == {"a"}
    # more than one target type, so a bare id is ambiguous
    assert await _status_code(client, subject=str(world["pat"])) == 400
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"b", "c"}


async def test_chaining(client, world):
    assert await _keys(client, world, **{"encounter.status": "in-progress"}) == {"a"}
    assert await _keys(
        client, world, **{"based-on:ServiceRequest.status": "active"}
    ) == {"a"}
    assert await _keys(
        client, world, **{"operator:Organization._id": str(world["org"])}
    ) == {"b"}


@pytest.mark.parametrize(
    ("param", "rtype", "key"),
    [
        ("patient", "Patient", "pat"),
        ("encounter", "Encounter", "enc"),
        ("operator", "Practitioner", "pra"),
        ("based-on", "ServiceRequest", "order"),
    ],
)
async def test_include(client, world, param, rtype, key):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"Media:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "pat", "patient", "a"),
        ("patients", "pat", "subject", "a"),
        ("practitioners", "pra", "operator", "a"),
        ("practitioners", "pra", "subject", "b"),
        ("organizations", "org", "operator", "b"),
        ("encounters", "enc", "encounter", "a"),
        ("service-requests", "order", "based-on", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"Media:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "Media", "include") == {world[expected]}


async def test_resources_that_name_a_media(client, world):
    media = {"reference": f"Media/{world['a']}"}

    async def post(route: str, body: dict) -> int:
        resp = await client.post(f"{API}/{route}/", json=body)
        assert resp.status_code == 201, resp.text
        return int(resp.json()["id"])

    report = await post(
        "diagnostic-reports",
        {"status": "final", "code": {"text": "Report"}, "media": [{"link": media}]},
    )
    investigation = await create_impression(
        client,
        impression_body(investigation=[{"code": {"text": "x"}, "item": [media]}]),
    )
    finding = await create_impression(
        client, impression_body(finding=[{"itemReference": media}])
    )
    derived = await create_observation(client, observation_body(derivedFrom=[media]))
    knowledge = await post("medication-knowledge", {"monograph": [{"source": media}]})
    for param, rtype, expected in (
        ("DiagnosticReport:media", "DiagnosticReport", report),
        ("ClinicalImpression:investigation", "ClinicalImpression", investigation),
        ("ClinicalImpression:finding-ref", "ClinicalImpression", finding),
        ("Observation:derived-from", "Observation", derived),
        ("MedicationKnowledge:monograph", "MedicationKnowledge", knowledge),
    ):
        bundle = await _search(client, {"_id": str(world["a"]), "_revinclude": param})
        assert _of_type(bundle, rtype, "include") == {expected}, param
    chained = await client.get(
        f"{API}/diagnostic-reports/", params={"media.status": "completed"}
    )
    assert chained.json()["total"] == 1, chained.text


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"Media/{world['a']}"}],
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
    bundle = await _search(client, {"_sort": "created", "created:missing": "false"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["a"], world["b"]]
    by_type = await _search(client, {"_sort": "-type", "type:missing": "false"})
    assert [int(e["resource"]["id"]) for e in by_type["entry"]] == [
        world["b"],
        world["a"],
    ]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "completed"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "MEDIA-A"})
    assert post.json()["total"] == 1
