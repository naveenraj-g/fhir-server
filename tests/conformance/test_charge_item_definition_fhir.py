"""FHIR R4 conformance for `to_fhir_charge_item_definition()`, checked against
google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

The resource is stored content-based: it lives whole in the row's `content`, and the read mapper
only stamps `id` and `meta` onto it. So each case below is a `content` document as the write path
would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.charge_item_definition import to_fhir_charge_item_definition
from app.models.charge_item_definition import ChargeItemDefinitionModel
from tests.integration.charge_item_definition.support import full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.charge_item_definition_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {
    "url": "https://fhir-server.dev/fhir/ChargeItemDefinition/1",
    "status": "active",
}
FULL = {
    k: v
    for k, v in full_body({"organization": 190001, "medication": 250000}).items()
    if k != "resourceType"
}


def _definition(content: dict, **overrides) -> ChargeItemDefinitionModel:
    fields = {
        "charge_item_definition_id": 710000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ChargeItemDefinitionModel(**fields)


CASES = {
    "minimal": _definition(BASE),
    "full": _definition(FULL),
    "updated_by_and_updated_at": _definition(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _definition({**BASE, "status": s})
        for s in ("draft", "active", "retired", "unknown")
    },
    **{
        f"price_{t}": _definition(
            {**BASE, "propertyGroup": [{"priceComponent": [{"type": t}]}]}
        )
        for t in ("base", "surcharge", "deduction", "discount", "tax", "informational")
    },
    # every top-level element of the full document on its own
    **{
        f"element_{name}": _definition({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_charge_item_definition_is_valid_r4(name):
    assert_valid(pb2.ChargeItemDefinition, to_fhir_charge_item_definition(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_charge_item_definition(_definition(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "ChargeItemDefinition"
    assert served["id"] == "710000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "live"}),
        ("misspelled element", {"titel": "x"}),
        ("title as a number", {"title": 1}),
        ("bad date", {"date": "yesterday"}),
        (
            "bad price type",
            {"propertyGroup": [{"priceComponent": [{"type": "free"}]}]},
        ),
        ("price without type", {"propertyGroup": [{"priceComponent": [{}]}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {
        "resourceType": "ChargeItemDefinition",
        "id": "710000",
        **BASE,
        **broken,
    }
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.ChargeItemDefinition, validate=True
        )
