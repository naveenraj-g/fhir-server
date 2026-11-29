"""FHIR R4 conformance for `to_fhir_charge_item()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

ChargeItem is stored content-based: the resource lives whole in ChargeItemModel.content, and
to_fhir_charge_item() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.charge_item import to_fhir_charge_item
from app.models.charge_item import ChargeItemModel
from tests.integration.charge_item.support import full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.charge_item_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
CONCEPT = {"coding": [{"system": "urn:x", "code": "1"}]}
PATIENT = {"reference": "Patient/10001"}
BASE = {"status": "billable", "code": CONCEPT, "subject": PATIENT}
IDS = {
    "patient": 10001,
    "practitioner": 30001,
    "organization": 190001,
    "encounter": 20001,
    "account": 690000,
    "observation": 160000,
    "parent": 700000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _item(content: dict, **overrides) -> ChargeItemModel:
    fields = {
        "charge_item_id": 700000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ChargeItemModel(**fields)


CASES = {
    "minimal": _item(BASE),
    "full": _item(FULL),
    "updated_by_and_updated_at": _item(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _item({**BASE, "status": s})
        for s in (
            "planned",
            "billable",
            "not-billable",
            "aborted",
            "billed",
            "entered-in-error",
            "unknown",
        )
    },
    "occurrence_date_time": _item({**BASE, "occurrenceDateTime": "2026-01-15"}),
    "occurrence_timing": _item(
        {**BASE, "occurrenceTiming": {"event": ["2026-01-15T10:00:00Z"]}}
    ),
    "product_reference": _item(
        {**BASE, "productReference": {"reference": "Medication/250000"}}
    ),
    # every top-level element of the full document on its own
    **{
        f"element_{name}": _item({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_charge_item_is_valid_r4(name):
    assert_valid(pb2.ChargeItem, to_fhir_charge_item(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_charge_item(_item(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "ChargeItem" and served["id"] == "700000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "done"}),
        ("misspelled element", {"stauts": "billed"}),
        ("subject as a string", {"subject": "Patient/1"}),
        ("code as a string", {"code": "CONS"}),
        ("bad entered date", {"enteredDate": "yesterday"}),
        ("performer without actor", {"performer": [{"function": CONCEPT}]}),
        ("factor as a string", {"factorOverride": "high"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "ChargeItem", "id": "700000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.ChargeItem, validate=True
        )
