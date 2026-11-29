"""FHIR R4 conformance for `to_fhir_provenance()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Provenance is stored content-based: the resource lives whole in ProvenanceModel.content, and
to_fhir_provenance() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.provenance import to_fhir_provenance
from app.models.provenance import ProvenanceModel

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.provenance_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {
    "target": [{"reference": "Patient/10001"}],
    "recorded": "2026-01-15T10:05:00Z",
    "agent": [{"who": {"reference": "Practitioner/30001"}}],
}


def _provenance(content: dict, **overrides) -> ProvenanceModel:
    fields = {
        "provenance_id": 270000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ProvenanceModel(**fields)


ELEMENTS = {
    "occurred_date_time": {"occurredDateTime": "2026-01-15"},
    "occurred_period": {"occurredPeriod": {"start": "2026-01-01"}},
    "policy": {"policy": ["https://fhir-server.dev/policy/1"]},
    "location": {"location": {"reference": "Location/230000"}},
    "reason": {"reason": [{"text": "x"}]},
    "activity": {"activity": {"text": "update"}},
    "agent_full": {
        "agent": [
            {
                "type": {"text": "author"},
                "role": [{"text": "agent"}],
                "who": {"reference": "Device/630000"},
                "onBehalfOf": {"reference": "Organization/190001"},
            }
        ]
    },
    "signature": {
        "signature": [
            {
                "type": [{"system": "urn:iso-astm:E1762-95:2013", "code": "1.1"}],
                "when": "2026-01-15T10:05:00Z",
                "who": {"reference": "Practitioner/30001"},
                "data": "aGVsbG8=",
            }
        ]
    },
    "versioned_target": {"target": [{"reference": "Patient/10001/_history/2"}]},
    "extension": {
        "extension": [{"url": "https://fhir-server.dev/ext", "valueString": "x"}]
    },
}

CASES = {
    "minimal": _provenance(BASE),
    "updated_by_and_updated_at": _provenance(BASE, updated_by="u-2", updated_at=D),
    **{
        f"entity_role_{role}": _provenance(
            {
                **BASE,
                "entity": [{"role": role, "what": {"reference": "Patient/10001"}}],
            }
        )
        for role in ("derivation", "revision", "quotation", "source", "removal")
    },
    **{name: _provenance({**BASE, **extra}) for name, extra in ELEMENTS.items()},
}


@pytest.mark.parametrize("name", CASES)
def test_provenance_is_valid_r4(name):
    assert_valid(pb2.Provenance, to_fhir_provenance(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_provenance(_provenance(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "Provenance" and served["id"] == "270000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("recorded as object", {"recorded": {"value": "x"}}),
        ("misspelled element", {"targets": []}),
        ("bad instant", {"recorded": "yesterday"}),
        ("agent without who", {"agent": [{"type": {"text": "x"}}]}),
        ("entity without what", {"entity": [{"role": "source"}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Provenance", "id": "270000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Provenance, validate=True
        )
