"""FHIR R4 search over ImagingStudy (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/imagingstudy.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.imaging_study.support import (
    API,
    BASE,
    DCM,
    SOP_SYSTEM,
    STUDY_IDS,
    charge_item_body,
    concept,
    create_charge_item,
    create_encounter,
    create_endpoint,
    create_impression,
    create_observation,
    create_organization,
    create_patient,
    create_practitioner,
    create_service_request,
    create_study,
    encounter_body,
    impression_body,
    observation_body,
    series,
    service_request_body,
    study_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/imagingstudy-status"


@pytest.fixture
async def world(client):
    """c  a registered study with only a status and a subject elsewhere
    a  available, started 2026-01-15, for the patient and encounter, ordered by the service
       request, referrer / interpreter the practitioner, study endpoint `ep`, a CT series of
       the chest performed by the organization with one instance
    b  cancelled, started 2026-03-01, logical referrer, an MR series with series endpoint
       `ep2` performed by the practitioner
    """
    w = {}
    w["pat"] = await create_patient(client)
    w["enc"] = await create_encounter(client, encounter_body())
    w["pra"] = await create_practitioner(client)
    w["org"] = await create_organization(client)
    w["ep"] = await create_endpoint(client)
    w["ep2"] = await create_endpoint(client, name="Series API")
    w["order"] = await create_service_request(client, service_request_body())
    w["c"] = await create_study(client, study_body(status="registered"))
    practitioner = {"reference": f"Practitioner/{w['pra']}"}
    w["a"] = await create_study(
        client,
        study_body(
            identifier=[{"system": STUDY_IDS, "value": "STUDY-A"}],
            subject={"reference": f"Patient/{w['pat']}"},
            encounter={"reference": f"Encounter/{w['enc']}"},
            started="2026-01-15T09:30:00Z",
            basedOn=[{"reference": f"ServiceRequest/{w['order']}"}],
            referrer=practitioner,
            interpreter=[practitioner],
            endpoint=[{"reference": f"Endpoint/{w['ep']}"}],
            reasonCode=[concept("urn:reason", "pain", "Chest pain")],
            series=[
                series(
                    "1.2.3.1",
                    "CT",
                    bodySite={
                        "system": "urn:site",
                        "code": "chest",
                        "display": "Chest",
                    },
                    performer=[{"actor": {"reference": f"Organization/{w['org']}"}}],
                    instance=[
                        {
                            "uid": "1.2.3.1.1",
                            "sopClass": {
                                "system": SOP_SYSTEM,
                                "code": "urn:oid:1.2.840.1",
                            },
                        }
                    ],
                )
            ],
        ),
    )
    w["b"] = await create_study(
        client,
        study_body(
            status="cancelled",
            started="2026-03-01",
            referrer={"identifier": {"system": "urn:p", "value": "P-9"}},
            series=[
                series(
                    "4.5.6.1",
                    "MR",
                    endpoint=[{"reference": f"Endpoint/{w['ep2']}"}],
                    performer=[{"actor": practitioner}],
                )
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


# -- tokens and date ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("param", "value", "expected"),
    [
        ("identifier", "STUDY-A", {"a"}),
        ("identifier", f"{STUDY_IDS}|", {"a"}),
        ("status", "available", {"a"}),
        ("status", f"{STATUS}|cancelled", {"b"}),
        ("status", "urn:other|available", set()),
        ("status", "nonsense", set()),
        ("status:not", "available", {"b", "c"}),
        ("modality", "CT", {"a"}),
        ("modality", f"{DCM}|MR", {"b"}),
        ("modality", "CT,MR", {"a", "b"}),
        ("modality:not", "CT", {"b", "c"}),
        ("bodysite", "urn:site|chest", {"a"}),
        ("bodysite:text", "chest", {"a"}),
        ("dicom-class", f"{SOP_SYSTEM}|urn:oid:1.2.840.1", {"a"}),
        ("reason", "pain", {"a"}),
        ("reason:text", "chest", {"a"}),
        ("series", "1.2.3.1", {"a"}),
        ("series", "4.5.6.1", {"b"}),
        ("series", "urn:x|1.2.3.1", set()),
        ("instance", "1.2.3.1.1", {"a"}),
        ("instance", "1.2.3.1", set()),
        ("series:missing", "true", {"c"}),
        ("started", "2026-01-15", {"a"}),
        ("started", "2026", {"a", "b"}),
        ("started", "ge2026-02-01", {"b"}),
        ("started:missing", "true", {"c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


# -- references -----------------------------------------------------------------------------


async def test_row_references(client, world):
    assert await _keys(client, world, patient=str(world["pat"])) == {"a"}
    assert await _keys(client, world, subject=f"Patient/{world['pat']}") == {"a"}
    assert await _keys(client, world, encounter=str(world["enc"])) == {"a"}
    assert await _keys(client, world, referrer=f"Practitioner/{world['pra']}") == {"a"}
    assert await _keys(client, world, **{"referrer:identifier": "urn:p|P-9"}) == {"b"}
    # more than one target type, so a bare id is ambiguous
    assert await _status_code(client, subject=str(world["pat"])) == 400
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"b", "c"}


async def test_repeating_references(client, world):
    assert await _keys(client, world, basedon=f"ServiceRequest/{world['order']}") == {
        "a"
    }
    assert await _keys(client, world, interpreter=f"Practitioner/{world['pra']}") == {
        "a"
    }
    # the study's endpoint and a series' endpoint
    assert await _keys(client, world, endpoint=str(world["ep"])) == {"a"}
    assert await _keys(client, world, endpoint=str(world["ep2"])) == {"b"}
    assert await _keys(client, world, performer=f"Organization/{world['org']}") == {"a"}
    assert await _keys(
        client, world, **{"performer:Practitioner": str(world["pra"])}
    ) == {"b"}


async def test_chaining(client, world):
    assert await _keys(client, world, **{"encounter.status": "in-progress"}) == {"a"}
    assert await _keys(client, world, **{"endpoint.name": "Series"}) == {"b"}
    assert await _keys(
        client, world, **{"basedon:ServiceRequest.status": "active"}
    ) == {"a"}


@pytest.mark.parametrize(
    ("param", "rtype", "key"),
    [
        ("patient", "Patient", "pat"),
        ("encounter", "Encounter", "enc"),
        ("referrer", "Practitioner", "pra"),
        ("basedon", "ServiceRequest", "order"),
        ("endpoint", "Endpoint", "ep"),
        ("performer", "Organization", "org"),
    ],
)
async def test_include(client, world, param, rtype, key):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"ImagingStudy:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[key]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "pat", "patient", "a"),
        ("patients", "pat", "subject", "a"),
        ("encounters", "enc", "encounter", "a"),
        ("practitioners", "pra", "referrer", "a"),
        ("practitioners", "pra", "interpreter", "a"),
        ("practitioners", "pra", "performer", "b"),
        ("organizations", "org", "performer", "a"),
        ("endpoints", "ep2", "endpoint", "b"),
        ("service-requests", "order", "basedon", "a"),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"ImagingStudy:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "ImagingStudy", "include") == {world[expected]}


async def test_resources_that_name_a_study(client, world):
    study = {"reference": f"ImagingStudy/{world['a']}"}
    charge = await create_charge_item(client, charge_item_body(service=[study]))
    impression = await create_impression(
        client,
        impression_body(investigation=[{"code": {"text": "x"}, "item": [study]}]),
    )
    part = await create_observation(client, observation_body(partOf=[study]))
    derived = await create_observation(client, observation_body(derivedFrom=[study]))
    for param, rtype, expected in (
        ("ChargeItem:service", "ChargeItem", charge),
        ("ClinicalImpression:investigation", "ClinicalImpression", impression),
        ("Observation:part-of", "Observation", part),
        ("Observation:derived-from", "Observation", derived),
    ):
        bundle = await _search(client, {"_id": str(world["a"]), "_revinclude": param})
        assert _of_type(bundle, rtype, "include") == {expected}, param
    chained = await client.get(
        f"{API}/charge-items/",
        params={"service:ImagingStudy.modality": "CT"},
    )
    assert chained.json()["total"] == 1, chained.text


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"ImagingStudy/{world['a']}"}],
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
    bundle = await _search(client, {"_sort": "started", "started:missing": "false"})
    ids = [int(e["resource"]["id"]) for e in bundle["entry"]]
    assert ids == [world["a"], world["b"]]
    by_series = await _search(client, {"_sort": "-series", "series:missing": "false"})
    assert [int(e["resource"]["id"]) for e in by_series["entry"]] == [
        world["b"],
        world["a"],
    ]
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "available"}) == 400
    assert await _status_code(client, **{"series:text": "x"}) == 400
    post = await client.post(BASE + "/_search", data={"identifier": "STUDY-A"})
    assert post.json()["total"] == 1
