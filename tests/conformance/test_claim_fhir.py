"""FHIR R4 conformance for `to_fhir_claim()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Claim is stored content-based: the resource lives whole in ClaimModel.content, and
to_fhir_claim() only stamps `id` and `meta` onto it. So each case below is a `content` document
as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.claim import to_fhir_claim
from app.models.claim import ClaimModel
from tests.integration.claim.support import full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.claim_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
CONCEPT = {"coding": [{"system": "urn:x", "code": "1"}]}
PATIENT = {"reference": "Patient/10001"}
ORGANIZATION = {"reference": "Organization/190001"}
INSURANCE = [
    {"sequence": 1, "focal": True, "coverage": {"reference": "Coverage/240000"}}
]
BASE = {
    "status": "active",
    "type": CONCEPT,
    "use": "claim",
    "patient": PATIENT,
    "created": "2026-01-16",
    "provider": ORGANIZATION,
    "priority": CONCEPT,
    "insurance": INSURANCE,
}
IDS = {
    "patient": 10001,
    "practitioner": 30001,
    "organization": 190001,
    "location": 230000,
    "encounter": 20001,
    "device": 630000,
    "coverage": 240000,
    "claim": 170000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _claim(content: dict, **overrides) -> ClaimModel:
    fields = {
        "claim_id": 170000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ClaimModel(**fields)


CASES = {
    "minimal": _claim(BASE),
    "full": _claim(FULL),
    "updated_by_and_updated_at": _claim(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _claim({**BASE, "status": s})
        for s in ("active", "cancelled", "draft", "entered-in-error")
    },
    **{
        f"use_{u}": _claim({**BASE, "use": u})
        for u in ("claim", "preauthorization", "predetermination")
    },
    # every top-level element of the full document on its own
    **{
        f"element_{name}": _claim({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_claim_is_valid_r4(name):
    assert_valid(pb2.Claim, to_fhir_claim(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_claim(_claim(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "Claim" and served["id"] == "170000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "open"}),
        ("bad use", {"use": "quote"}),
        ("misspelled element", {"stauts": "active"}),
        ("patient as a string", {"patient": "Patient/1"}),
        ("bad created", {"created": "yesterday"}),
        ("item without productOrService", {"item": [{"sequence": 1}]}),
        ("insurance without coverage", {"insurance": [{"sequence": 1, "focal": True}]}),
        ("zero sequence", {"careTeam": [{"sequence": 0, "provider": ORGANIZATION}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Claim", "id": "170000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Claim, validate=True
        )
