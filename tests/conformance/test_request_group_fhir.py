"""FHIR R4 conformance for `to_fhir_request_group()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

RequestGroup is stored content-based: the resource lives whole in RequestGroupModel.content,
and to_fhir_request_group() only stamps `id` and `meta` onto it. So each case below is a
`content` document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.request_group import to_fhir_request_group
from app.models.request_group import RequestGroupModel
from tests.integration.request_group.support import full_body, group_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.request_group_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in group_body().items() if k != "resourceType"}
IDS = {"patient": 10001, "encounter": 20001, "practitioner": 30001}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _group(content: dict, **overrides) -> RequestGroupModel:
    fields = {
        "request_group_id": 800000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return RequestGroupModel(**fields)


CASES = {
    "minimal": _group(BASE),
    "full": _group(FULL),
    "updated_by_and_updated_at": _group(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _group({**BASE, "status": s})
        for s in (
            "draft",
            "active",
            "on-hold",
            "revoked",
            "completed",
            "entered-in-error",
            "unknown",
        )
    },
    **{
        f"priority_{p}": _group({**BASE, "priority": p})
        for p in ("routine", "urgent", "asap", "stat")
    },
    # every optional element of the full document on its own
    **{
        f"element_{name}": _group({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_request_group_is_valid_r4(name):
    assert_valid(pb2.RequestGroup, to_fhir_request_group(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_request_group(_group(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "RequestGroup"
    assert served["id"] == "800000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "done"}),
        ("bad intent", {**BASE, "intent": "wish"}),
        ("bad priority", {**BASE, "priority": "soon"}),
        ("missing status", _without("status")),
        ("missing intent", _without("intent")),
        ("misspelled element", {**BASE, "stauts": "active"}),
        ("subject as a string", {**BASE, "subject": "Patient/1"}),
        ("bad date", {**BASE, "authoredOn": "yesterday"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "RequestGroup", "id": "800000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.RequestGroup, validate=True
        )
