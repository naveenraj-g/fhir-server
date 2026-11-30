"""FHIR R4 conformance for `to_fhir_insurance_plan()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

InsurancePlan is stored content-based: the resource lives whole in InsurancePlanModel.content,
and to_fhir_insurance_plan() only stamps `id` and `meta` onto it. So each case below is a
`content` document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.insurance_plan import to_fhir_insurance_plan
from app.models.insurance_plan import InsurancePlanModel
from tests.integration.insurance_plan.support import full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.insurance_plan_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
CONCEPT = {"coding": [{"system": "urn:x", "code": "1"}]}
BASE = {"name": "Basic Plan"}
IDS = {"organization": 190001, "location": 230000, "endpoint": 620000}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _plan(content: dict, **overrides) -> InsurancePlanModel:
    fields = {
        "insurance_plan_id": 360000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return InsurancePlanModel(**fields)


CASES = {
    "minimal": _plan(BASE),
    "identifier_only": _plan({"identifier": [{"value": "X"}]}),
    "full": _plan(FULL),
    "updated_by_and_updated_at": _plan(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _plan({**BASE, "status": s})
        for s in ("draft", "active", "retired", "unknown")
    },
    # every top-level element of the full document on its own
    **{
        f"element_{name}": _plan({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_insurance_plan_is_valid_r4(name):
    assert_valid(pb2.InsurancePlan, to_fhir_insurance_plan(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_insurance_plan(_plan(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "InsurancePlan" and served["id"] == "360000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "live"}),
        ("misspelled element", {"stauts": "active"}),
        ("owner as a string", {"ownedBy": "Organization/1"}),
        ("type as a string", {"type": "medical"}),
        ("bad period", {"period": {"start": "yesterday"}}),
        ("coverage without type", {"coverage": [{"benefit": [{"type": CONCEPT}]}]}),
        ("coverage without benefit", {"coverage": [{"type": CONCEPT}]}),
        ("bad address use", {"contact": [{"address": {"use": "office"}}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "InsurancePlan", "id": "360000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.InsurancePlan, validate=True
        )
