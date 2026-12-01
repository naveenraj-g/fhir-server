"""FHIR R4 conformance for `to_fhir_supply_delivery()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

SupplyDelivery is stored content-based: the resource lives whole in SupplyDeliveryModel.content,
and to_fhir_supply_delivery() only stamps `id` and `meta` onto it. So each case below is a
`content` document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.supply_delivery import to_fhir_supply_delivery
from app.models.supply_delivery import SupplyDeliveryModel
from tests.integration.supply_delivery.support import delivery_body, full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.supply_delivery_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in delivery_body().items() if k != "resourceType"}
IDS = {
    "patient": 10001,
    "practitioner": 30001,
    "organization": 190000,
    "location": 230000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _delivery(content: dict, **overrides) -> SupplyDeliveryModel:
    fields = {
        "supply_delivery_id": 820000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return SupplyDeliveryModel(**fields)


CASES = {
    "minimal": _delivery(BASE),
    "full": _delivery(FULL),
    "updated_by_and_updated_at": _delivery(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _delivery({"status": s})
        for s in ("in-progress", "completed", "abandoned", "entered-in-error")
    },
    # every element of the full document on its own
    **{f"element_{name}": _delivery({name: value}) for name, value in FULL.items()},
}


@pytest.mark.parametrize("name", CASES)
def test_supply_delivery_is_valid_r4(name):
    assert_valid(pb2.SupplyDelivery, to_fhir_supply_delivery(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_supply_delivery(_delivery(FULL))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == FULL
    assert served["resourceType"] == "SupplyDelivery"
    assert served["id"] == "820000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "active"}),
        ("misspelled element", {"stauts": "completed"}),
        ("patient as a string", {"patient": "Patient/1"}),
        ("bad date", {"occurrenceDateTime": "yesterday"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "SupplyDelivery", "id": "820000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.SupplyDelivery, validate=True
        )
