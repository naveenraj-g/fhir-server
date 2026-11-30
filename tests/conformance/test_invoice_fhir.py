"""FHIR R4 conformance for `to_fhir_invoice()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Invoice is stored content-based: the resource lives whole in InvoiceModel.content, and
to_fhir_invoice() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.invoice import to_fhir_invoice
from app.models.invoice import InvoiceModel
from tests.integration.invoice.support import full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.invoice_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
CONCEPT = {"coding": [{"system": "urn:x", "code": "1"}]}
BASE = {"status": "issued"}
IDS = {
    "patient": 10001,
    "practitioner": 30001,
    "organization": 190001,
    "account": 690000,
    "charge_item": 700000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _invoice(content: dict, **overrides) -> InvoiceModel:
    fields = {
        "invoice_id": 210000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return InvoiceModel(**fields)


CASES = {
    "minimal": _invoice(BASE),
    "full": _invoice(FULL),
    "updated_by_and_updated_at": _invoice(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _invoice({"status": s})
        for s in ("draft", "issued", "balanced", "cancelled", "entered-in-error")
    },
    **{
        f"price_component_{t}": _invoice({**BASE, "totalPriceComponent": [{"type": t}]})
        for t in (
            "base",
            "surcharge",
            "deduction",
            "discount",
            "tax",
            "informational",
        )
    },
    # every top-level element of the full document on its own
    **{
        f"element_{name}": _invoice({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_invoice_is_valid_r4(name):
    assert_valid(pb2.Invoice, to_fhir_invoice(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_invoice(_invoice(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "Invoice" and served["id"] == "210000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "paid"}),
        ("misspelled element", {"stauts": "issued"}),
        ("subject as a string", {"subject": "Patient/1"}),
        ("type as a string", {"type": "outpatient"}),
        ("bad date", {"date": "yesterday"}),
        ("participant without actor", {"participant": [{"role": CONCEPT}]}),
        ("bad price component type", {"totalPriceComponent": [{"type": "fee"}]}),
        ("total as a number", {"totalNet": 750}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Invoice", "id": "210000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Invoice, validate=True
        )
