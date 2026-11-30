"""FHIR R4 conformance for `to_fhir_payment_notice()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

PaymentNotice is stored content-based: the resource lives whole in PaymentNoticeModel.content,
and to_fhir_payment_notice() only stamps `id` and `meta` onto it. So each case below is a
`content` document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.payment_notice import to_fhir_payment_notice
from app.models.payment_notice import PaymentNoticeModel
from tests.integration.payment_notice.support import full_body, notice_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.payment_notice_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in notice_body().items() if k != "resourceType"}
IDS = {
    "claim": 170000,
    "response": 180000,
    "organization": 190001,
    "practitioner": 30001,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _notice(content: dict, **overrides) -> PaymentNoticeModel:
    fields = {
        "payment_notice_id": 730000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return PaymentNoticeModel(**fields)


CASES = {
    "minimal": _notice(BASE),
    "full": _notice(FULL),
    "updated_by_and_updated_at": _notice(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _notice({**BASE, "status": s})
        for s in ("active", "cancelled", "draft", "entered-in-error")
    },
    # every optional element of the full document on its own
    **{
        f"element_{name}": _notice({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_payment_notice_is_valid_r4(name):
    assert_valid(pb2.PaymentNotice, to_fhir_payment_notice(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_payment_notice(_notice(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "PaymentNotice" and served["id"] == "730000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "live"}),
        ("missing status", _without("status")),
        ("missing created", _without("created")),
        ("missing payment", _without("payment")),
        ("missing recipient", _without("recipient")),
        ("missing amount", _without("amount")),
        ("misspelled element", {**BASE, "stauts": "active"}),
        ("provider as a string", {**BASE, "provider": "Organization/1"}),
        ("bad payment date", {**BASE, "paymentDate": "yesterday"}),
        ("payment status as a string", {**BASE, "paymentStatus": "paid"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "PaymentNotice", "id": "730000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.PaymentNotice, validate=True
        )
