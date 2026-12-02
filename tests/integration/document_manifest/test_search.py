"""FHIR R4 search over DocumentManifest (https://www.hl7.org/fhir/R4/search.html,
https://www.hl7.org/fhir/R4/documentmanifest.html#search).

One block per search parameter, then chaining, `_include` / `_revinclude`, result parameters and
handling.
"""

import pytest

from tests.integration.document_manifest.support import (
    ACT_CODE,
    API,
    BASE,
    IDS,
    create_manifest,
    create_targets,
    manifest_body,
)

ALL = {"a", "b", "c"}
STATUS = "http://hl7.org/fhir/document-reference-status"


@pytest.fixture
async def world(client):
    """a  a current LABS manifest about the patient, created 2026-01-15, authored by the
          practitioner and the organization, for the organization and the patient, listing the
          patient and the practitioner, related to the practitioner
    b  a superseded manifest about the practitioner, authored by the device, created 2026-03-01
    c  a bare entered-in-error manifest
    """
    w = await create_targets(client)
    patient = {"reference": f"Patient/{w['patient']}"}
    prac = {"reference": f"Practitioner/{w['practitioner']}"}
    org = {"reference": f"Organization/{w['organization']}"}
    w["a"] = await create_manifest(
        client,
        manifest_body(
            masterIdentifier={"system": IDS, "value": "MASTER-1"},
            identifier=[{"system": IDS, "value": "DM-1"}],
            type={"coding": [{"system": ACT_CODE, "code": "LABS"}]},
            subject=patient,
            created="2026-01-15T10:00:00Z",
            author=[prac, org],
            recipient=[org, patient],
            source="https://fhir-server.dev/source/a",
            description="Discharge documents",
            content=[patient, prac],
            related=[{"identifier": {"system": IDS, "value": "DM-0"}, "ref": prac}],
        ),
    )
    w["b"] = await create_manifest(
        client,
        manifest_body(
            status="superseded",
            subject=prac,
            created="2026-03-01T09:00:00Z",
            author=[{"reference": f"Device/{w['device']}"}],
            source="https://fhir-server.dev/other/b",
            description="Referral pack",
            type={"text": "Referral"},
        ),
    )
    w["c"] = await create_manifest(client, manifest_body(status="entered-in-error"))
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
        ("status", "current", {"a"}),
        ("status", f"{STATUS}|superseded", {"b"}),
        ("status", "urn:other|current", set()),
        ("status", "nonsense", set()),
        ("status:not", "current", {"b", "c"}),
        ("status", "current,superseded", {"a", "b"}),
        ("created", "2026-01", {"a"}),
        ("created", "ge2026-02-01", {"b"}),
        ("created", "lt2026-02-01", {"a"}),
        ("created:missing", "true", {"c"}),
        ("description", "discharge", {"a"}),
        ("description", "documents", set()),  # starts-with
        ("description:contains", "documents", {"a"}),
        ("description:exact", "Referral pack", {"b"}),
        ("description:missing", "true", {"c"}),
        ("source", "https://fhir-server.dev/source/a", {"a"}),
        ("source:below", "https://fhir-server.dev/source", {"a"}),
        ("source:above", "https://fhir-server.dev/other/b/v2", {"b"}),
        ("source:missing", "true", {"c"}),
        ("type", f"{ACT_CODE}|LABS", {"a"}),
        ("type", "LABS", {"a"}),
        ("type:text", "referral", {"b"}),
        ("type:missing", "true", {"c"}),
        ("identifier", f"{IDS}|MASTER-1", {"a"}),
        ("identifier", f"{IDS}|DM-1", {"a"}),
        ("identifier", f"{IDS}|DM-0", set()),  # that one is a related identifier
        ("identifier:missing", "true", {"b", "c"}),
        ("related-id", f"{IDS}|DM-0", {"a"}),
        ("related-id", f"{IDS}|DM-1", set()),
        ("related-id:missing", "true", {"b", "c"}),
    ],
)
async def test_values(client, world, param, value, expected):
    assert await _keys(client, world, **{param: value}) == expected


@pytest.mark.parametrize(
    ("param", "rtype", "target", "expected"),
    [
        ("subject", "Patient", "patient", {"a"}),
        ("subject", "Practitioner", "practitioner", {"b"}),
        ("author", "Practitioner", "practitioner", {"a"}),
        ("author", "Organization", "organization", {"a"}),
        ("author", "Device", "device", {"b"}),
        ("recipient", "Organization", "organization", {"a"}),
        ("recipient", "Patient", "patient", {"a"}),
        ("item", "Patient", "patient", {"a"}),
        ("item", "Practitioner", "practitioner", {"a"}),
        ("related-ref", "Practitioner", "practitioner", {"a"}),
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
    # the practitioner-subject manifest and the bare one have no patient
    assert await _keys(client, world, **{"patient:missing": "true"}) == {"b", "c"}
    assert await _keys(client, world, **{"patient.name": "zzz"}) == set()


async def test_multi_target_references_reject_a_bare_id(client, world):
    for param in ("subject", "author", "recipient", "item", "related-ref"):
        value = str(world["organization"])
        assert await _status_code(client, **{param: value}) == 400, param


async def test_missing_reference(client, world):
    assert await _keys(client, world, **{"subject:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"author:missing": "true"}) == {"c"}
    assert await _keys(client, world, **{"recipient:missing": "false"}) == {"a"}
    assert await _keys(client, world, **{"related-ref:missing": "true"}) == {"b", "c"}


async def test_a_type_is_part_of_the_reference_match(client, world):
    wrong = f"Organization/{world['practitioner']}"
    assert await _keys(client, world, author=wrong) == set()


@pytest.mark.parametrize(
    ("param", "rtype", "target"),
    [
        ("patient", "Patient", "patient"),
        ("subject", "Patient", "patient"),
        ("author", "Practitioner", "practitioner"),
        ("author", "Organization", "organization"),
        ("recipient", "Organization", "organization"),
        ("recipient", "Patient", "patient"),
        ("item", "Patient", "patient"),
        ("related-ref", "Practitioner", "practitioner"),
    ],
)
async def test_include(client, world, param, rtype, target):
    bundle = await _search(
        client, {"_id": str(world["a"]), "_include": f"DocumentManifest:{param}"}
    )
    assert _of_type(bundle, rtype, "include") == {world[target]}


@pytest.mark.parametrize(
    ("route", "key", "param", "expected"),
    [
        ("patients", "patient", "subject", {"a"}),
        ("patients", "patient", "patient", {"a"}),
        ("patients", "patient", "recipient", {"a"}),
        ("practitioners", "practitioner", "subject", {"b"}),
        ("practitioners", "practitioner", "author", {"a"}),
        ("organizations", "organization", "author", {"a"}),
        ("organizations", "organization", "recipient", {"a"}),
        ("devices", "device", "author", {"b"}),
    ],
)
async def test_revinclude_from_the_targets(client, world, route, key, param, expected):
    resp = await client.get(
        f"{API}/{route}/",
        params={"_id": str(world[key]), "_revinclude": f"DocumentManifest:{param}"},
    )
    assert resp.status_code == 200, resp.text
    assert _of_type(resp.json(), "DocumentManifest", "include") == {
        world[k] for k in expected
    }


async def test_entry_full_url_uses_the_route(client, world):
    bundle = await _search(client, {"_id": str(world["a"])})
    assert bundle["entry"][0]["fullUrl"].endswith(f"/document-manifests/{world['a']}")


async def test_revinclude_provenance(client, world):
    provenance = await client.post(
        f"{API}/provenances/",
        json={
            "target": [{"reference": f"DocumentManifest/{world['a']}"}],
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
        "author",
        "created",
        "description",
        "identifier",
        "item",
        "patient",
        "recipient",
        "related-id",
        "related-ref",
        "source",
        "status",
        "subject",
        "type",
    ):
        assert await _status_code(client, _sort=name) == 200, name
    page = await _search(client, {"_count": "1"})
    assert len(page["entry"]) == 1 and page["total"] == 3
    assert await _keys(client, world, colour="red") == ALL
    assert await _status_code(client, **{"status:exact": "current"}) == 400
    post = await client.post(BASE + "/_search", data={"status": "current"})
    assert post.json()["total"] == 1
