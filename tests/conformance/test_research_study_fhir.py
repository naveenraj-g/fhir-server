"""FHIR R4 conformance for `to_fhir_research_study()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

ResearchStudy is stored content-based: the resource lives whole in ResearchStudyModel.content,
and to_fhir_research_study() only stamps `id` and `meta` onto it. So each case below is a
`content` document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.research_study import to_fhir_research_study
from app.models.research_study import ResearchStudyModel
from tests.integration.research_study.support import full_body, study_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.research_study_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in study_body().items() if k != "resourceType"}
IDS = {
    "organization": 190001,
    "practitioner": 30001,
    "location": 230001,
    "protocol": 420001,
    "study": 890001,
    "group": 430001,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}
STATUSES = (
    "active",
    "administratively-completed",
    "approved",
    "closed-to-accrual",
    "closed-to-accrual-and-intervention",
    "completed",
    "disapproved",
    "in-review",
    "temporarily-closed-to-accrual",
    "temporarily-closed-to-accrual-and-intervention",
    "withdrawn",
)


def _study(content: dict, **overrides) -> ResearchStudyModel:
    fields = {
        "research_study_id": 890000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ResearchStudyModel(**fields)


CASES = {
    "minimal": _study(BASE),
    "full": _study(FULL),
    "updated_by_and_updated_at": _study(BASE, updated_by="u-2", updated_at=D),
    **{f"status_{s}": _study({**BASE, "status": s}) for s in STATUSES},
    # every optional element of the full document on its own
    **{
        f"element_{name}": _study({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_research_study_is_valid_r4(name):
    assert_valid(pb2.ResearchStudy, to_fhir_research_study(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_research_study(_study(FULL))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == FULL
    assert served["resourceType"] == "ResearchStudy"
    assert served["id"] == "890000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "open"}),
        ("missing status", {}),
        ("misspelled element", {**BASE, "titel": "x"}),
        ("sponsor as a string", {**BASE, "sponsor": "Organization/1"}),
        ("site as an object", {**BASE, "site": {"display": "x"}}),
        ("arm without a name", {**BASE, "arm": [{"description": "d"}]}),
        ("bad period date", {**BASE, "period": {"start": "soon"}}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "ResearchStudy", "id": "890000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.ResearchStudy, validate=True
        )
