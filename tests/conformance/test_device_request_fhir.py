"""FHIR R4 conformance for `to_fhir_device_request()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

DeviceRequest is stored content-based: the resource lives whole in DeviceRequestModel.content,
and to_fhir_device_request() only stamps `id` and `meta` onto it. So each case below is a
`content` document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.device_request import to_fhir_device_request
from app.models.device_request import DeviceRequestModel
from tests.integration.device_request.support import full_body, request_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.device_request_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in request_body().items() if k != "resourceType"}
IDS = {
    "patient": 10001,
    "encounter": 20001,
    "practitioner": 30001,
    "organization": 190001,
    "device": 630000,
    "prior": 130000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _request(content: dict, **overrides) -> DeviceRequestModel:
    fields = {
        "device_request_id": 130000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return DeviceRequestModel(**fields)


CASES = {
    "minimal": _request(BASE),
    "full": _request(FULL),
    "occurrence_date_time": _request({**BASE, "occurrenceDateTime": "2026-01-01"}),
    "occurrence_timing": _request(
        {**BASE, "occurrenceTiming": {"event": ["2026-01-01"]}}
    ),
    "updated_by_and_updated_at": _request(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _request({**BASE, "status": s})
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
    # every optional element of the full document on its own
    **{
        f"element_{name}": _request({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE and not name.startswith("code")
    },
}


@pytest.mark.parametrize("name", CASES)
def test_device_request_is_valid_r4(name):
    assert_valid(pb2.DeviceRequest, to_fhir_device_request(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_device_request(_request(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "DeviceRequest" and served["id"] == "130000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "done"}),
        ("bad intent", {**BASE, "intent": "wish"}),
        ("bad priority", {**BASE, "priority": "soon"}),
        ("missing intent", _without("intent")),
        ("missing code", _without("codeCodeableConcept")),
        ("missing subject", _without("subject")),
        ("misspelled element", {**BASE, "stauts": "active"}),
        ("subject as a string", {**BASE, "subject": "Patient/1"}),
        ("bad authored date", {**BASE, "authoredOn": "yesterday"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "DeviceRequest", "id": "130000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.DeviceRequest, validate=True
        )
