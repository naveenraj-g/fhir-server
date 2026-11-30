"""FHIR R4 conformance for `to_fhir_payment_reconciliation()`, checked against
google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

PaymentReconciliation is stored content-based: the resource lives whole in
PaymentReconciliationModel.content, and to_fhir_payment_reconciliation() only stamps `id` and
`meta` onto it. So each case below is a `content` document as the write path would store it, run
through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.payment_reconciliation import to_fhir_payment_reconciliation
from app.models.payment_reconciliation import PaymentReconciliationModel
from tests.integration.payment_reconciliation.support import (
    full_body,
    reconciliation_body,
)

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.payment_reconciliation_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in reconciliation_body().items() if k != "resourceType"}
IDS = {"task": 280000, "organization": 190001, "practitioner": 30001}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _record(content: dict, **overrides) -> PaymentReconciliationModel:
    fields = {
        "payment_reconciliation_id": 740000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return PaymentReconciliationModel(**fields)


CASES = {
    "minimal": _record(BASE),
    "full": _record(FULL),
    "updated_by_and_updated_at": _record(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _record({**BASE, "status": s})
        for s in ("active", "cancelled", "draft", "entered-in-error")
    },
    **{
        f"outcome_{o}": _record({**BASE, "outcome": o})
        for o in ("queued", "complete", "error", "partial")
    },
    # every optional element of the full document on its own
    **{
        f"element_{name}": _record({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_payment_reconciliation_is_valid_r4(name):
    assert_valid(pb2.PaymentReconciliation, to_fhir_payment_reconciliation(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_payment_reconciliation(_record(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "PaymentReconciliation"
    assert served["id"] == "740000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "live"}),
        ("bad outcome", {**BASE, "outcome": "done"}),
        ("missing status", _without("status")),
        ("missing created", _without("created")),
        ("missing payment date", _without("paymentDate")),
        ("missing payment amount", _without("paymentAmount")),
        ("misspelled element", {**BASE, "stauts": "active"}),
        ("issuer as a string", {**BASE, "paymentIssuer": "Organization/1"}),
        ("detail without type", {**BASE, "detail": [{"date": "2026-01-01"}]}),
        ("bad note type", {**BASE, "processNote": [{"type": "email"}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "PaymentReconciliation", "id": "740000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.PaymentReconciliation, validate=True
        )
