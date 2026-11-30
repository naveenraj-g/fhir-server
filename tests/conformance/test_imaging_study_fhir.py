"""FHIR R4 conformance for `to_fhir_imaging_study()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

ImagingStudy is stored content-based: the resource lives whole in ImagingStudyModel.content, and
to_fhir_imaging_study() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.imaging_study import to_fhir_imaging_study
from app.models.imaging_study import ImagingStudyModel
from tests.integration.imaging_study.support import full_body, series, study_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.imaging_study_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in study_body().items() if k != "resourceType"}
IDS = {
    "patient": 10001,
    "encounter": 20001,
    "practitioner": 30001,
    "organization": 190001,
    "endpoint": 620000,
    "order": 80000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _study(content: dict, **overrides) -> ImagingStudyModel:
    fields = {
        "imaging_study_id": 750000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ImagingStudyModel(**fields)


CASES = {
    "minimal": _study(BASE),
    "full": _study(FULL),
    "series_only": _study({**BASE, "series": [series()]}),
    "updated_by_and_updated_at": _study(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _study({**BASE, "status": s})
        for s in (
            "registered",
            "available",
            "cancelled",
            "entered-in-error",
            "unknown",
        )
    },
    # every optional element of the full document on its own
    **{
        f"element_{name}": _study({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_imaging_study_is_valid_r4(name):
    assert_valid(pb2.ImagingStudy, to_fhir_imaging_study(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_imaging_study(_study(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "ImagingStudy" and served["id"] == "750000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "done"}),
        ("missing status", _without("status")),
        ("missing subject", _without("subject")),
        ("misspelled element", {**BASE, "stauts": "available"}),
        ("subject as a string", {**BASE, "subject": "Patient/1"}),
        ("series without uid", {**BASE, "series": [{"modality": {"code": "CT"}}]}),
        ("series without modality", {**BASE, "series": [{"uid": "1.2"}]}),
        (
            "instance without sop class",
            {**BASE, "series": [series(instance=[{"uid": "1.2"}])]},
        ),
        ("performer without actor", {**BASE, "series": [series(performer=[{}])]}),
        ("negative count", {**BASE, "numberOfSeries": -1}),
        ("bad started", {**BASE, "started": "yesterday"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "ImagingStudy", "id": "750000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.ImagingStudy, validate=True
        )
