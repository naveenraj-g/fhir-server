"""FHIR R4 conformance for `to_fhir_audit_event()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

AuditEvent is stored content-based: the resource lives whole in AuditEventModel.content, and
to_fhir_audit_event() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.audit_event import to_fhir_audit_event
from app.models.audit_event import AuditEventModel

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.audit_event_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
CODING = {"system": "urn:x", "code": "1"}
CONCEPT = {"coding": [CODING]}
AGENT = {"requestor": True}
SOURCE = {"observer": {"reference": "Device/630000"}}
BASE = {
    "type": CODING,
    "recorded": "2026-01-15T10:00:00Z",
    "agent": [AGENT],
    "source": SOURCE,
}


def _audit_event(content: dict, **overrides) -> AuditEventModel:
    fields = {
        "audit_event_id": 340000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return AuditEventModel(**fields)


ELEMENTS = {
    "subtype": {"subtype": [CODING]},
    "period": {"period": {"start": "2026-01-01"}},
    "outcome_desc": {"outcomeDesc": "ok"},
    "purpose_of_event": {"purposeOfEvent": [CONCEPT]},
    "agent": {
        "agent": [
            {
                "type": CONCEPT,
                "role": [CONCEPT],
                "who": {"reference": "Practitioner/30001"},
                "altId": "a",
                "name": "n",
                "requestor": False,
                "location": {"reference": "Location/230000"},
                "policy": ["urn:p"],
                "media": CODING,
                "network": {"address": "192.0.2.1", "type": "2"},
                "purposeOfUse": [CONCEPT],
            }
        ]
    },
    "source": {"source": {"site": "s", "type": [CODING], **SOURCE}},
    "entity": {
        "entity": [
            {
                "what": {"reference": "Patient/10001"},
                "type": CODING,
                "role": CODING,
                "lifecycle": CODING,
                "securityLabel": [CODING],
                "name": "n",
                "description": "d",
                "detail": [
                    {"type": "a", "valueString": "x"},
                    {"type": "b", "valueBase64Binary": "aGVsbG8="},
                ],
            },
            {"query": "aGVsbG8="},
        ]
    },
}

CASES = {
    "minimal": _audit_event(BASE),
    **{
        f"action_{a}": _audit_event({**BASE, "action": a})
        for a in ("C", "R", "U", "D", "E")
    },
    **{
        f"outcome_{o}": _audit_event({**BASE, "outcome": o})
        for o in ("0", "4", "8", "12")
    },
    **{name: _audit_event({**BASE, **extra}) for name, extra in ELEMENTS.items()},
}


@pytest.mark.parametrize("name", CASES)
def test_audit_event_is_valid_r4(name):
    assert_valid(pb2.AuditEvent, to_fhir_audit_event(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_audit_event(_audit_event(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "AuditEvent" and served["id"] == "340000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad action", {"action": "X"}),
        ("bad outcome", {"outcome": "1"}),
        ("misspelled element", {"actoin": "R"}),
        ("type as a string", {"type": "rest"}),
        ("bad instant", {"recorded": "yesterday"}),
        ("agent without requestor", {"agent": [{"name": "n"}]}),
        ("source without observer", {"source": {"site": "s"}}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "AuditEvent", "id": "340000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.AuditEvent, validate=True
        )
