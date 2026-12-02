"""FHIR R4 conformance for `to_fhir_adverse_event()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

AdverseEvent is stored content-based: the resource lives whole in AdverseEventModel.content,
and to_fhir_adverse_event() only stamps `id` and `meta` onto it. So each case below is a
`content` document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.adverse_event import to_fhir_adverse_event
from app.models.adverse_event import AdverseEventModel
from tests.integration.adverse_event.support import event_body, full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.adverse_event_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in event_body().items() if k != "resourceType"}
IDS = {
    "patient": 10001,
    "practitioner": 30001,
    "location": 230000,
    "condition": 120000,
    "medication": 250000,
    "study": 890000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _event(content: dict, **overrides) -> AdverseEventModel:
    fields = {
        "adverse_event_id": 830000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return AdverseEventModel(**fields)


CASES = {
    "minimal": _event(BASE),
    "potential": _event({**BASE, "actuality": "potential"}),
    "full": _event(FULL),
    "updated_by_and_updated_at": _event(BASE, updated_by="u-2", updated_at=D),
    # every optional element of the full document on its own
    **{
        f"element_{name}": _event({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_adverse_event_is_valid_r4(name):
    assert_valid(pb2.AdverseEvent, to_fhir_adverse_event(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_adverse_event(_event(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "AdverseEvent"
    assert served["id"] == "830000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad actuality", {**BASE, "actuality": "maybe"}),
        ("missing actuality", _without("actuality")),
        ("missing subject", _without("subject")),
        ("misspelled element", {**BASE, "actualty": "actual"}),
        ("subject as a string", {**BASE, "subject": "Patient/1"}),
        ("suspect without instance", {**BASE, "suspectEntity": [{"causality": []}]}),
        ("bad date", {**BASE, "date": "yesterday"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "AdverseEvent", "id": "830000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.AdverseEvent, validate=True
        )
