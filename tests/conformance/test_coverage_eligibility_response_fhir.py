"""FHIR R4 conformance for `to_fhir_coverage_eligibility_response()`, checked against
google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

The resource is stored content-based: it lives whole in the row's `content`, and the read mapper
only stamps `id` and `meta` onto it. So each case below is a `content` document as the write path
would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.coverage_eligibility_response import (
    to_fhir_coverage_eligibility_response,
)
from app.models.coverage_eligibility_response import CoverageEligibilityResponseModel

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.coverage_eligibility_response_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
CONCEPT = {"coding": [{"system": "urn:x", "code": "1"}]}
PATIENT = {"reference": "Patient/10001"}
ORGANIZATION = {"reference": "Organization/190001"}
COVERAGE = {"reference": "Coverage/240000"}
BASE = {
    "status": "active",
    "purpose": ["validation"],
    "patient": PATIENT,
    "created": "2026-01-16",
    "request": {"reference": "CoverageEligibilityRequest/670000"},
    "outcome": "complete",
    "insurer": ORGANIZATION,
}


def _response(content: dict, **overrides) -> CoverageEligibilityResponseModel:
    fields = {
        "coverage_eligibility_response_id": 680000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return CoverageEligibilityResponseModel(**fields)


ELEMENTS = {
    "identifier": {"identifier": [{"system": "urn:e", "value": "1"}]},
    "serviced_date": {"servicedDate": "2026-01-20"},
    "serviced_period": {"servicedPeriod": {"start": "2026-01-20"}},
    "requestor": {"requestor": ORGANIZATION},
    "disposition": {"disposition": "d"},
    "insurance": {
        "insurance": [
            {
                "coverage": COVERAGE,
                "inforce": True,
                "benefitPeriod": {"start": "2026-01-01"},
                "item": [
                    {
                        "category": CONCEPT,
                        "modifier": [CONCEPT],
                        "provider": {"reference": "Practitioner/30001"},
                        "excluded": False,
                        "name": "n",
                        "description": "d",
                        "network": CONCEPT,
                        "unit": CONCEPT,
                        "term": CONCEPT,
                        "benefit": [
                            {
                                "type": CONCEPT,
                                "allowedMoney": {"value": 1, "currency": "INR"},
                                "usedMoney": {"value": 1, "currency": "INR"},
                            },
                            {
                                "type": CONCEPT,
                                "allowedUnsignedInt": 1,
                                "usedString": "s",
                            },
                        ],
                        "authorizationRequired": True,
                        "authorizationSupporting": [CONCEPT],
                        "authorizationUrl": "https://fhir-server.dev/a",
                    }
                ],
            }
        ]
    },
    "pre_auth_ref": {"preAuthRef": "p"},
    "form": {"form": CONCEPT},
    "error": {"error": [{"code": CONCEPT}]},
}

CASES = {
    "minimal": _response(BASE),
    "updated_by_and_updated_at": _response(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _response({**BASE, "status": s})
        for s in ("active", "cancelled", "draft", "entered-in-error")
    },
    **{
        f"outcome_{o}": _response({**BASE, "outcome": o})
        for o in ("queued", "complete", "error", "partial")
    },
    **{name: _response({**BASE, **extra}) for name, extra in ELEMENTS.items()},
}


@pytest.mark.parametrize("name", CASES)
def test_coverage_eligibility_response_is_valid_r4(name):
    assert_valid(
        pb2.CoverageEligibilityResponse,
        to_fhir_coverage_eligibility_response(CASES[name]),
    )


def test_mapper_serves_content_unchanged():
    served = to_fhir_coverage_eligibility_response(_response(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "CoverageEligibilityResponse"
    assert served["id"] == "680000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "open"}),
        ("bad outcome", {"outcome": "done"}),
        ("bad purpose", {"purpose": ["curiosity"]}),
        ("misspelled element", {"outcom": "complete"}),
        ("patient as a string", {"patient": "Patient/1"}),
        ("bad created", {"created": "yesterday"}),
        ("insurance without coverage", {"insurance": [{"inforce": True}]}),
        ("error without code", {"error": [{}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {
        "resourceType": "CoverageEligibilityResponse",
        "id": "680000",
        **BASE,
        **broken,
    }
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.CoverageEligibilityResponse, validate=True
        )
