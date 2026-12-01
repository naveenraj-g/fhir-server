"""FHIR R4 conformance for `to_fhir_device_use_statement()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

DeviceUseStatement is stored content-based: the resource lives whole in
DeviceUseStatementModel.content, and to_fhir_device_use_statement() only stamps `id` and `meta`
onto it. So each case below is a `content` document as the write path would store it, run through
the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.device_use_statement import to_fhir_device_use_statement
from app.models.device_use_statement import DeviceUseStatementModel
from tests.integration.device_use_statement.support import full_body, statement_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.device_use_statement_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in statement_body().items() if k != "resourceType"}
FULL = {
    k: v
    for k, v in full_body({"patient": 10001, "device": 630000}).items()
    if k != "resourceType"
}


def _statement(content: dict, **overrides) -> DeviceUseStatementModel:
    fields = {
        "device_use_statement_id": 770000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return DeviceUseStatementModel(**fields)


CASES = {
    "minimal": _statement(BASE),
    "full": _statement(FULL),
    "timing_date_time": _statement({**BASE, "timingDateTime": "2026-01-01"}),
    "timing_timing": _statement({**BASE, "timingTiming": {"event": ["2026-01-01"]}}),
    "updated_by_and_updated_at": _statement(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _statement({**BASE, "status": s})
        for s in (
            "active",
            "completed",
            "entered-in-error",
            "intended",
            "stopped",
            "on-hold",
        )
    },
    # every optional element of the full document on its own
    **{
        f"element_{name}": _statement({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_device_use_statement_is_valid_r4(name):
    assert_valid(pb2.DeviceUseStatement, to_fhir_device_use_statement(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_device_use_statement(_statement(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "DeviceUseStatement"
    assert served["id"] == "770000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "done"}),
        ("missing status", _without("status")),
        ("missing subject", _without("subject")),
        ("missing device", _without("device")),
        ("misspelled element", {**BASE, "stauts": "active"}),
        ("subject as a string", {**BASE, "subject": "Patient/1"}),
        ("bad recorded date", {**BASE, "recordedOn": "yesterday"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "DeviceUseStatement", "id": "770000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.DeviceUseStatement, validate=True
        )
