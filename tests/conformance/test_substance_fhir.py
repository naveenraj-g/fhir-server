"""FHIR R4 conformance for `to_fhir_substance()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Substance is stored content-based: the resource lives whole in SubstanceModel.content, and
to_fhir_substance() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.substance import to_fhir_substance
from app.models.substance import SubstanceModel

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.substance_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {"code": {"text": "Saline"}}
ML = {"value": 5, "unit": "mL", "system": "http://unitsofmeasure.org", "code": "mL"}


def _substance(content: dict, **overrides) -> SubstanceModel:
    fields = {
        "substance_id": 640000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return SubstanceModel(**fields)


FULL = {
    **BASE,
    "identifier": [{"system": "https://fhir-server.dev/ids", "value": "A-1"}],
    "status": "active",
    "category": [{"coding": [{"system": "https://fhir-server.dev/c", "code": "drug"}]}],
    "description": "Sodium chloride solution",
    "instance": [
        {
            "identifier": {"system": "https://fhir-server.dev/box", "value": "B-1"},
            "expiry": "2028-12-31",
            "quantity": ML,
        }
    ],
    "ingredient": [
        {
            "quantity": {"numerator": ML, "denominator": ML},
            "substanceCodeableConcept": {"text": "NaCl"},
        },
        {"substanceReference": {"reference": "Substance/640001"}},
    ],
    "extension": [{"url": "https://fhir-server.dev/ext", "valueString": "x"}],
}

CASES = {
    "minimal": _substance(BASE),
    "full": _substance(FULL),
    "updated_by_and_updated_at": _substance(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _substance({**BASE, "status": s})
        for s in ("active", "inactive", "entered-in-error")
    },
    **{
        f"element_{key}": _substance({**BASE, key: value})
        for key, value in FULL.items()
        if key not in ("code", "extension")
    },
}


@pytest.mark.parametrize("name", CASES)
def test_substance_is_valid_r4(name):
    assert_valid(pb2.Substance, to_fhir_substance(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_substance(_substance(FULL))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == FULL
    assert served["resourceType"] == "Substance" and served["id"] == "640000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("status as object", {"status": {"code": "active"}}),
        ("misspelled element", {"ingredients": []}),
        ("description as list", {"description": ["a"]}),
        ("ingredient without substance", {"ingredient": [{"quantity": {}}]}),
        ("bad expiry", {"instance": [{"expiry": "soon"}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Substance", "id": "640000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Substance, validate=True
        )


def test_validator_requires_code():
    from google.fhir.r4 import json_format

    with pytest.raises(Exception):  # noqa: B017
        json_format.json_fhir_string_to_proto(
            fhir_json_text({"resourceType": "Substance"}), pb2.Substance, validate=True
        )
