"""FHIR R4 conformance for `to_fhir_body_structure()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

BodyStructure is stored content-based: the resource lives whole in BodyStructureModel.content,
and to_fhir_body_structure() only stamps `id` and `meta` onto it. So each case below is a
`content` document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.body_structure import to_fhir_body_structure
from app.models.body_structure import BodyStructureModel
from tests.integration.body_structure.support import body_structure_body, full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.body_structure_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in body_structure_body().items() if k != "resourceType"}
IDS = {"patient": 10001, "practitioner": 30001}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _structure(content: dict, **overrides) -> BodyStructureModel:
    fields = {
        "body_structure_id": 850000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return BodyStructureModel(**fields)


CASES = {
    "minimal": _structure(BASE),
    "full": _structure(FULL),
    "updated_by_and_updated_at": _structure(BASE, updated_by="u-2", updated_at=D),
    "inactive": _structure({**BASE, "active": False}),
    "text_only_concepts": _structure(
        {**BASE, "morphology": {"text": "Mass"}, "location": {"text": "Arm"}}
    ),
    # every optional element of the full document on its own
    **{
        f"element_{name}": _structure({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_body_structure_is_valid_r4(name):
    assert_valid(pb2.BodyStructure, to_fhir_body_structure(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_body_structure(_structure(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "BodyStructure"
    assert served["id"] == "850000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("missing patient", {}),
        ("misspelled element", {**BASE, "morfology": {"text": "x"}}),
        ("patient as a string", {"patient": "Patient/1"}),
        ("location as a string", {**BASE, "location": "arm"}),
        ("active as text", {**BASE, "active": "yes"}),
        ("identifier as a string", {**BASE, "identifier": "BS-1"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "BodyStructure", "id": "850000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.BodyStructure, validate=True
        )
