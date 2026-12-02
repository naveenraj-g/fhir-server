"""FHIR R4 conformance for `to_fhir_basic()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Basic is stored content-based: the resource lives whole in BasicModel.content, and
to_fhir_basic() only stamps `id` and `meta` onto it. So each case below is a `content` document
as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.basic import to_fhir_basic
from app.models.basic import BasicModel
from tests.integration.basic.support import basic_body, full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.basic_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in basic_body().items() if k != "resourceType"}
IDS = {"practitioner": 30001, "organization": 190001, "patient": 10001}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _basic(content: dict, **overrides) -> BasicModel:
    fields = {
        "basic_id": 960000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return BasicModel(**fields)


CASES = {
    "minimal": _basic(BASE),
    "full": _basic(FULL),
    "updated_by_and_updated_at": _basic(BASE, updated_by="u-2", updated_at=D),
    "text_only_code": _basic({"code": {"text": "Loose note"}}),
    "partial_created": _basic({**BASE, "created": "2026-01"}),
    "logical_subject": _basic(
        {**BASE, "subject": {"identifier": {"system": "urn:s", "value": "X"}}}
    ),
    # every optional element of the full document on its own
    **{
        f"element_{name}": _basic({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_basic_is_valid_r4(name):
    assert_valid(pb2.Basic, to_fhir_basic(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_basic(_basic(FULL))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == FULL
    assert served["resourceType"] == "Basic"
    assert served["id"] == "960000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("missing code", {}),
        ("misspelled element", {**BASE, "topicName": "x"}),
        ("code as a string", {"code": "referral"}),
        ("subject as a list", {**BASE, "subject": [{"reference": "Patient/1"}]}),
        ("author as a list", {**BASE, "author": [{"reference": "Practitioner/1"}]}),
        ("identifier as an object", {**BASE, "identifier": {"value": "x"}}),
        ("created not a date", {**BASE, "created": "last tuesday"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Basic", "id": "960000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Basic, validate=True
        )
