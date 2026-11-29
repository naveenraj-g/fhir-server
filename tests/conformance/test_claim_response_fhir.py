"""FHIR R4 conformance for `to_fhir_claim_response()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

The resource is stored content-based: it lives whole in the row's `content`, and the read mapper
only stamps `id` and `meta` onto it. So each case below is a `content` document as the write path
would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.claim_response import to_fhir_claim_response
from app.models.claim_response import ClaimResponseModel
from tests.integration.claim_response.support import full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.claim_response_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
CONCEPT = {"coding": [{"system": "urn:x", "code": "1"}]}
PATIENT = {"reference": "Patient/10001"}
ORGANIZATION = {"reference": "Organization/190001"}
BASE = {
    "status": "active",
    "type": CONCEPT,
    "use": "claim",
    "patient": PATIENT,
    "created": "2026-01-20",
    "insurer": ORGANIZATION,
    "outcome": "complete",
}
IDS = {
    "patient": 10001,
    "practitioner": 30001,
    "organization": 190001,
    "location": 230000,
    "claim": 170000,
    "coverage": 240000,
    "previous": 180000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _response(content: dict, **overrides) -> ClaimResponseModel:
    fields = {
        "claim_response_id": 180000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ClaimResponseModel(**fields)


CASES = {
    "minimal": _response(BASE),
    "full": _response(FULL),
    "updated_by_and_updated_at": _response(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _response({**BASE, "status": s})
        for s in ("active", "cancelled", "draft", "entered-in-error")
    },
    **{
        f"use_{u}": _response({**BASE, "use": u})
        for u in ("claim", "preauthorization", "predetermination")
    },
    **{
        f"outcome_{o}": _response({**BASE, "outcome": o})
        for o in ("queued", "complete", "error", "partial")
    },
    **{
        f"note_{t}": _response({**BASE, "processNote": [{"type": t, "text": "n"}]})
        for t in ("display", "print", "printoper")
    },
    # every top-level element of the full document on its own
    **{
        f"element_{name}": _response({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_claim_response_is_valid_r4(name):
    assert_valid(pb2.ClaimResponse, to_fhir_claim_response(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_claim_response(_response(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "ClaimResponse" and served["id"] == "180000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "open"}),
        ("bad use", {"use": "quote"}),
        ("bad outcome", {"outcome": "done"}),
        ("bad note type", {"processNote": [{"type": "shout", "text": "n"}]}),
        ("misspelled element", {"outcom": "complete"}),
        ("patient as a string", {"patient": "Patient/1"}),
        ("bad created", {"created": "yesterday"}),
        ("item without adjudication", {"item": [{"itemSequence": 1}]}),
        ("total without category", {"total": [{"amount": {"value": 1}}]}),
        ("error without code", {"error": [{}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "ClaimResponse", "id": "180000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.ClaimResponse, validate=True
        )
