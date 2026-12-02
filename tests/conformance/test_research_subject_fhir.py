"""FHIR R4 conformance for `to_fhir_research_subject()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

ResearchSubject is stored content-based: the resource lives whole in
ResearchSubjectModel.content, and to_fhir_research_subject() only stamps `id` and `meta` onto
it. So each case below is a `content` document as the write path would store it, run through the
real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.research_subject import to_fhir_research_subject
from app.models.research_subject import ResearchSubjectModel
from tests.integration.research_subject.support import full_body, subject_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.research_subject_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in subject_body().items() if k != "resourceType"}
IDS = {"study": 890001, "patient": 10001}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}
STATUSES = (
    "candidate",
    "eligible",
    "follow-up",
    "ineligible",
    "not-registered",
    "off-study",
    "on-study",
    "on-study-intervention",
    "on-study-observation",
    "pending-on-study",
    "potential-candidate",
    "screening",
    "withdrawn",
)


def _subject(content: dict, **overrides) -> ResearchSubjectModel:
    fields = {
        "research_subject_id": 900000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ResearchSubjectModel(**fields)


CASES = {
    "minimal": _subject(BASE),
    "full": _subject(FULL),
    "updated_by_and_updated_at": _subject(BASE, updated_by="u-2", updated_at=D),
    **{f"status_{s}": _subject({**BASE, "status": s}) for s in STATUSES},
    # every optional element of the full document on its own
    **{
        f"element_{name}": _subject({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_research_subject_is_valid_r4(name):
    assert_valid(pb2.ResearchSubject, to_fhir_research_subject(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_research_subject(_subject(FULL))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == FULL
    assert served["resourceType"] == "ResearchSubject"
    assert served["id"] == "900000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "enrolled"}),
        ("missing status", _without("status")),
        ("missing study", _without("study")),
        ("missing individual", _without("individual")),
        ("misspelled element", {**BASE, "arm": "x"}),
        ("study as a string", {**BASE, "study": "ResearchStudy/1"}),
        ("bad period date", {**BASE, "period": {"start": "soon"}}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "ResearchSubject", "id": "900000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.ResearchSubject, validate=True
        )
