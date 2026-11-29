"""FHIR R4 conformance for `to_fhir_coverage()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Coverage is stored content-based: the resource lives whole in CoverageModel.content, and
to_fhir_coverage() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.coverage import to_fhir_coverage
from app.models.coverage import CoverageModel

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.coverage_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
CONCEPT = {"coding": [{"system": "urn:x", "code": "1"}]}
PATIENT = {"reference": "Patient/10001"}
ORGANIZATION = {"reference": "Organization/190001"}
BASE = {"status": "active", "beneficiary": PATIENT, "payor": [ORGANIZATION]}


def _coverage(content: dict, **overrides) -> CoverageModel:
    fields = {
        "coverage_id": 240000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return CoverageModel(**fields)


ELEMENTS = {
    "identifier": {"identifier": [{"system": "urn:c", "value": "1"}]},
    "type": {"type": CONCEPT},
    "policy_holder": {"policyHolder": ORGANIZATION},
    "subscriber": {"subscriber": PATIENT},
    "subscriber_id": {"subscriberId": "S"},
    "dependent": {"dependent": "0"},
    "relationship": {"relationship": CONCEPT},
    "period": {"period": {"start": "2026-01-01"}},
    "payors": {"payor": [ORGANIZATION, PATIENT]},
    "class": {"class": [{"type": CONCEPT, "value": "1", "name": "n"}]},
    "order": {"order": 1},
    "network": {"network": "n"},
    "cost_money": {
        "costToBeneficiary": [
            {
                "type": CONCEPT,
                "valueMoney": {"value": 1, "currency": "INR"},
                "exception": [{"type": CONCEPT, "period": {"end": "2026-01-01"}}],
            }
        ]
    },
    "cost_quantity": {"costToBeneficiary": [{"valueQuantity": {"value": 1}}]},
    "subrogation": {"subrogation": True},
    "contract": {"contract": [{"reference": "Contract/1"}]},
}

CASES = {
    "minimal": _coverage(BASE),
    "updated_by_and_updated_at": _coverage(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _coverage({**BASE, "status": s})
        for s in ("active", "cancelled", "draft", "entered-in-error")
    },
    **{name: _coverage({**BASE, **extra}) for name, extra in ELEMENTS.items()},
}


@pytest.mark.parametrize("name", CASES)
def test_coverage_is_valid_r4(name):
    assert_valid(pb2.Coverage, to_fhir_coverage(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_coverage(_coverage(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "Coverage" and served["id"] == "240000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "ended"}),
        ("misspelled element", {"stauts": "active"}),
        ("beneficiary as a string", {"beneficiary": "Patient/1"}),
        ("bad period", {"period": {"start": "yesterday"}}),
        ("class without value", {"class": [{"type": CONCEPT}]}),
        ("negative order", {"order": -1}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Coverage", "id": "240000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Coverage, validate=True
        )
