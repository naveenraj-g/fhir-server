"""FHIR R4 conformance for `to_fhir_explanation_of_benefit()`, checked against
google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

ExplanationOfBenefit is stored content-based: the resource lives whole in
ExplanationOfBenefitModel.content, and to_fhir_explanation_of_benefit() only stamps `id` and
`meta` onto it. So each case below is a `content` document as the write path would store it, run
through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.explanation_of_benefit import to_fhir_explanation_of_benefit
from app.models.explanation_of_benefit import ExplanationOfBenefitModel
from tests.integration.explanation_of_benefit.support import eob_body, full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.explanation_of_benefit_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
CONCEPT = {"coding": [{"system": "urn:x", "code": "1"}]}
BASE = {k: v for k, v in eob_body().items() if k != "resourceType"}
IDS = {
    "patient": 10001,
    "practitioner": 30001,
    "organization": 190001,
    "location": 230000,
    "encounter": 20001,
    "device": 630000,
    "coverage": 240001,
    "claim": 170000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _eob(content: dict, **overrides) -> ExplanationOfBenefitModel:
    fields = {
        "explanation_of_benefit_id": 720000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ExplanationOfBenefitModel(**fields)


CASES = {
    "minimal": _eob(BASE),
    "full": _eob(FULL),
    "updated_by_and_updated_at": _eob(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _eob({**BASE, "status": s})
        for s in ("active", "cancelled", "draft", "entered-in-error")
    },
    **{
        f"use_{u}": _eob({**BASE, "use": u})
        for u in ("claim", "preauthorization", "predetermination")
    },
    **{
        f"outcome_{o}": _eob({**BASE, "outcome": o})
        for o in ("queued", "complete", "error", "partial")
    },
    # every top-level element of the full document on its own
    **{
        f"element_{name}": _eob({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_explanation_of_benefit_is_valid_r4(name):
    assert_valid(pb2.ExplanationOfBenefit, to_fhir_explanation_of_benefit(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_explanation_of_benefit(_eob(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "ExplanationOfBenefit"
    assert served["id"] == "720000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "paid"}),
        ("bad use", {"use": "bill"}),
        ("bad outcome", {"outcome": "done"}),
        ("misspelled element", {"stauts": "active"}),
        ("patient as a string", {"patient": "Patient/1"}),
        ("type as a string", {"type": "professional"}),
        ("bad created", {"created": "yesterday"}),
        ("insurance without coverage", {"insurance": [{"focal": True}]}),
        ("total without amount", {"total": [{"category": CONCEPT}]}),
        ("item without productOrService", {"item": [{"sequence": 1}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {
        "resourceType": "ExplanationOfBenefit",
        "id": "720000",
        **BASE,
        **broken,
    }
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.ExplanationOfBenefit, validate=True
        )
