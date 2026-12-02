"""FHIR R4 conformance for `to_fhir_message_header()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

MessageHeader is stored content-based: the resource lives whole in MessageHeaderModel.content,
and to_fhir_message_header() only stamps `id` and `meta` onto it. So each case below is a
`content` document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.message_header import to_fhir_message_header
from app.models.message_header import MessageHeaderModel
from tests.integration.message_header.support import full_body, header_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.message_header_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in header_body().items() if k != "resourceType"}
IDS = {
    "practitioner": 30001,
    "organization": 190001,
    "device": 630001,
    "patient": 10001,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}
CODES = ("ok", "transient-error", "fatal-error")


def _header(content: dict, **overrides) -> MessageHeaderModel:
    fields = {
        "message_header_id": 920000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return MessageHeaderModel(**fields)


CASES = {
    "minimal": _header(BASE),
    "full": _header(FULL),
    "updated_by_and_updated_at": _header(BASE, updated_by="u-2", updated_at=D),
    "event_uri": _header(
        {
            "eventUri": "https://fhir-server.dev/fhir/MessageDefinition/custom",
            "source": BASE["source"],
        }
    ),
    **{
        f"response_{c}": _header({**BASE, "response": {"identifier": "m-1", "code": c}})
        for c in CODES
    },
    # every optional element of the full document on its own
    **{
        f"element_{name}": _header({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_message_header_is_valid_r4(name):
    assert_valid(pb2.MessageHeader, to_fhir_message_header(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_message_header(_header(FULL))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == FULL
    assert served["resourceType"] == "MessageHeader"
    assert served["id"] == "920000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("missing event", _without("eventCoding")),
        ("missing source", _without("source")),
        ("source without an endpoint", {**BASE, "source": {"name": "x"}}),
        (
            "destination without an endpoint",
            {**BASE, "destination": [{"name": "x"}]},
        ),
        (
            "bad response code",
            {**BASE, "response": {"identifier": "m", "code": "maybe"}},
        ),
        ("response without a code", {**BASE, "response": {"identifier": "m"}}),
        ("misspelled element", {**BASE, "topic": "x"}),
        ("sender as a string", {**BASE, "sender": "Organization/1"}),
        ("focus as an object", {**BASE, "focus": {"display": "x"}}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "MessageHeader", "id": "920000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.MessageHeader, validate=True
        )
