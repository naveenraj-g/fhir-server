"""FHIR R4 conformance for `to_fhir_coverage_eligibility_request()`, checked against
google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

The resource is stored content-based: it lives whole in the row's `content`, and the read mapper
only stamps `id` and `meta` onto it. So each case below is a `content` document as the write path
would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.coverage_eligibility_request import (
    to_fhir_coverage_eligibility_request,
)
from app.models.coverage_eligibility_request import CoverageEligibilityRequestModel

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.coverage_eligibility_request_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
CONCEPT = {"coding": [{"system": "urn:x", "code": "1"}]}
PATIENT = {"reference": "Patient/10001"}
ORGANIZATION = {"reference": "Organization/190001"}
LOCATION = {"reference": "Location/230000"}
BASE = {
    "status": "active",
    "purpose": ["validation"],
    "patient": PATIENT,
    "created": "2026-01-15",
    "insurer": ORGANIZATION,
}


def _request(content: dict, **overrides) -> CoverageEligibilityRequestModel:
    fields = {
        "coverage_eligibility_request_id": 670000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return CoverageEligibilityRequestModel(**fields)


ELEMENTS = {
    "identifier": {"identifier": [{"system": "urn:e", "value": "1"}]},
    "priority": {"priority": CONCEPT},
    "serviced_date": {"servicedDate": "2026-01-20"},
    "serviced_period": {"servicedPeriod": {"start": "2026-01-20"}},
    "enterer": {"enterer": {"reference": "Practitioner/30001"}},
    "provider": {"provider": ORGANIZATION},
    "facility": {"facility": LOCATION},
    "supporting_info": {
        "supportingInfo": [
            {"sequence": 1, "information": PATIENT, "appliesToAll": True}
        ]
    },
    "insurance": {
        "insurance": [
            {
                "focal": True,
                "coverage": {"reference": "Coverage/240000"},
                "businessArrangement": "b",
            }
        ]
    },
    "item": {
        "item": [
            {
                "supportingInfoSequence": [1],
                "category": CONCEPT,
                "productOrService": CONCEPT,
                "modifier": [CONCEPT],
                "provider": {"reference": "Practitioner/30001"},
                "quantity": {"value": 1},
                "unitPrice": {"value": 1, "currency": "INR"},
                "facility": LOCATION,
                "diagnosis": [
                    {"diagnosisCodeableConcept": CONCEPT},
                    {"diagnosisReference": {"reference": "Condition/120000"}},
                ],
                "detail": [PATIENT],
            }
        ]
    },
}

CASES = {
    "minimal": _request(BASE),
    "updated_by_and_updated_at": _request(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _request({**BASE, "status": s})
        for s in ("active", "cancelled", "draft", "entered-in-error")
    },
    **{
        f"purpose_{p}": _request({**BASE, "purpose": [p]})
        for p in ("auth-requirements", "benefits", "discovery", "validation")
    },
    **{name: _request({**BASE, **extra}) for name, extra in ELEMENTS.items()},
}


@pytest.mark.parametrize("name", CASES)
def test_coverage_eligibility_request_is_valid_r4(name):
    assert_valid(
        pb2.CoverageEligibilityRequest,
        to_fhir_coverage_eligibility_request(CASES[name]),
    )


def test_mapper_serves_content_unchanged():
    served = to_fhir_coverage_eligibility_request(_request(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "CoverageEligibilityRequest"
    assert served["id"] == "670000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "open"}),
        ("bad purpose", {"purpose": ["curiosity"]}),
        ("misspelled element", {"stauts": "active"}),
        ("patient as a string", {"patient": "Patient/1"}),
        ("bad created", {"created": "yesterday"}),
        ("insurance without coverage", {"insurance": [{"focal": True}]}),
        ("zero sequence", {"supportingInfo": [{"sequence": 0, "information": {}}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {
        "resourceType": "CoverageEligibilityRequest",
        "id": "670000",
        **BASE,
        **broken,
    }
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.CoverageEligibilityRequest, validate=True
        )
