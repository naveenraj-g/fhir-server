"""FHIR R4 conformance for `to_fhir_supply_request()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

SupplyRequest is stored content-based: the resource lives whole in SupplyRequestModel.content,
and to_fhir_supply_request() only stamps `id` and `meta` onto it. So each case below is a
`content` document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.supply_request import to_fhir_supply_request
from app.models.supply_request import SupplyRequestModel
from tests.integration.supply_request.support import full_body, supply_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.supply_request_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in supply_body().items() if k != "resourceType"}
IDS = {
    "patient": 10001,
    "practitioner": 30001,
    "organization": 190000,
    "location": 230000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _supply(content: dict, **overrides) -> SupplyRequestModel:
    fields = {
        "supply_request_id": 810000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return SupplyRequestModel(**fields)


CASES = {
    "minimal": _supply(BASE),
    "full": _supply(FULL),
    "updated_by_and_updated_at": _supply(BASE, updated_by="u-2", updated_at=D),
    "item_reference": _supply(
        {
            "quantity": {"value": 1},
            "itemReference": {"reference": "Medication/250000"},
        }
    ),
    **{
        f"status_{s}": _supply({**BASE, "status": s})
        for s in (
            "draft",
            "active",
            "suspended",
            "cancelled",
            "completed",
            "entered-in-error",
            "unknown",
        )
    },
    # every optional element of the full document on its own
    **{
        f"element_{name}": _supply({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_supply_request_is_valid_r4(name):
    assert_valid(pb2.SupplyRequest, to_fhir_supply_request(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_supply_request(_supply(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "SupplyRequest"
    assert served["id"] == "810000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "done"}),
        ("bad priority", {**BASE, "priority": "soon"}),
        ("missing quantity", _without("quantity")),
        ("missing item", _without("itemCodeableConcept")),
        ("misspelled element", {**BASE, "stauts": "active"}),
        ("requester as a string", {**BASE, "requester": "Patient/1"}),
        ("bad date", {**BASE, "authoredOn": "yesterday"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "SupplyRequest", "id": "810000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.SupplyRequest, validate=True
        )
