"""FHIR R4 conformance for `to_fhir_vision_prescription()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

VisionPrescription is stored content-based: the resource lives whole in
VisionPrescriptionModel.content, and to_fhir_vision_prescription() only stamps `id` and `meta`
onto it. So each case below is a `content` document as the write path would store it, run
through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.vision_prescription import to_fhir_vision_prescription
from app.models.vision_prescription import VisionPrescriptionModel
from tests.integration.vision_prescription.support import (
    full_body,
    prescription_body,
)

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.vision_prescription_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in prescription_body().items() if k != "resourceType"}
IDS = {"patient": 10001, "encounter": 20001, "practitioner": 30001}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _prescription(content: dict, **overrides) -> VisionPrescriptionModel:
    fields = {
        "vision_prescription_id": 840000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return VisionPrescriptionModel(**fields)


def _prism(base: str) -> dict:
    lens = {**BASE["lensSpecification"][0], "prism": [{"amount": 1.0, "base": base}]}
    return {**BASE, "lensSpecification": [lens]}


CASES = {
    "minimal": _prescription(BASE),
    "full": _prescription(FULL),
    "updated_by_and_updated_at": _prescription(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _prescription({**BASE, "status": s})
        for s in ("active", "cancelled", "draft", "entered-in-error")
    },
    **{f"prism_{b}": _prescription(_prism(b)) for b in ("up", "down", "in", "out")},
    # every optional element of the full document on its own
    **{
        f"element_{name}": _prescription({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_vision_prescription_is_valid_r4(name):
    assert_valid(pb2.VisionPrescription, to_fhir_vision_prescription(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_vision_prescription(_prescription(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "VisionPrescription"
    assert served["id"] == "840000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "completed"}),
        (
            "bad eye",
            {
                **BASE,
                "lensSpecification": [{"product": {"text": "x"}, "eye": "both"}],
            },
        ),
        ("missing status", _without("status")),
        ("missing patient", _without("patient")),
        ("missing prescriber", _without("prescriber")),
        ("missing lensSpecification", _without("lensSpecification")),
        ("misspelled element", {**BASE, "stauts": "active"}),
        ("patient as a string", {**BASE, "patient": "Patient/1"}),
        ("bad date", {**BASE, "dateWritten": "yesterday"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "VisionPrescription", "id": "840000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.VisionPrescription, validate=True
        )
