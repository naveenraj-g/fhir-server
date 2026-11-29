"""FHIR R4 conformance for `to_fhir_composition()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Composition is stored content-based: the resource lives whole in CompositionModel.content, and
to_fhir_composition() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.composition import to_fhir_composition
from app.models.composition import CompositionModel

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.composition_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {
    "status": "final",
    "type": {"coding": [{"system": "http://loinc.org", "code": "18842-5"}]},
    "date": "2026-01-15",
    "author": [{"reference": "Practitioner/30001"}],
    "title": "Discharge summary",
}
NARRATIVE = {
    "status": "generated",
    "div": '<div xmlns="http://www.w3.org/1999/xhtml">x</div>',
}


def _composition(content: dict, **overrides) -> CompositionModel:
    fields = {
        "composition_id": 650000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return CompositionModel(**fields)


ELEMENTS = {
    "identifier": {"identifier": {"system": "urn:d", "value": "1"}},
    "category": {"category": [{"text": "x"}]},
    "subject": {"subject": {"reference": "Patient/10001"}},
    "encounter": {"encounter": {"reference": "Encounter/20001"}},
    "attester": {
        "attester": [
            {
                "mode": "legal",
                "time": "2026-01-15",
                "party": {"reference": "Organization/190001"},
            }
        ]
    },
    "custodian": {"custodian": {"reference": "Organization/190001"}},
    "relates_to_identifier": {
        "relatesTo": [{"code": "replaces", "targetIdentifier": {"value": "0"}}]
    },
    "relates_to_reference": {
        "relatesTo": [
            {"code": "appends", "targetReference": {"reference": "Composition/1"}}
        ]
    },
    "event": {
        "event": [
            {
                "code": [{"text": "x"}],
                "period": {"start": "2026-01-01"},
                "detail": [{"reference": "Encounter/20001"}],
            }
        ]
    },
    "section": {
        "section": [
            {
                "title": "a",
                "code": {"text": "c"},
                "author": [{"reference": "Practitioner/30001"}],
                "focus": {"reference": "Patient/10001"},
                "text": NARRATIVE,
                "mode": "snapshot",
                "orderedBy": {"text": "date"},
                "entry": [{"reference": "Observation/160001"}],
                "section": [{"title": "b", "emptyReason": {"text": "nil"}}],
            }
        ]
    },
}

CASES = {
    "minimal": _composition(BASE),
    "updated_by_and_updated_at": _composition(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _composition({**BASE, "status": s})
        for s in ("preliminary", "final", "amended", "entered-in-error")
    },
    **{
        f"confidentiality_{c}": _composition({**BASE, "confidentiality": c})
        for c in ("U", "L", "M", "N", "R", "V")
    },
    **{name: _composition({**BASE, **extra}) for name, extra in ELEMENTS.items()},
}


@pytest.mark.parametrize("name", CASES)
def test_composition_is_valid_r4(name):
    assert_valid(pb2.Composition, to_fhir_composition(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_composition(_composition(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "Composition" and served["id"] == "650000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("status as object", {"status": {"code": "final"}}),
        ("misspelled element", {"titel": "x"}),
        ("title as list", {"title": ["a"]}),
        ("bad date", {"date": "yesterday"}),
        ("attester without mode", {"attester": [{"time": "2026-01-01"}]}),
        ("relatesTo without target", {"relatesTo": [{"code": "replaces"}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Composition", "id": "650000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Composition, validate=True
        )
