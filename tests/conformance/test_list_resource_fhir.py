"""FHIR R4 conformance for `to_fhir_list_resource()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

List is stored content-based: the resource lives whole in ListModel.content, and
to_fhir_list_resource() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.list_resource import to_fhir_list_resource
from app.models.list_resource import ListModel

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.list_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {"status": "current", "mode": "working"}
ITEM = {"reference": "Observation/160001"}


def _list(content: dict, **overrides) -> ListModel:
    fields = {
        "list_resource_id": 660000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ListModel(**fields)


ELEMENTS = {
    "identifier": {"identifier": [{"system": "urn:l", "value": "1"}]},
    "title": {"title": "Problems"},
    "code": {"code": {"text": "x"}},
    "subject": {"subject": {"reference": "Patient/10001"}},
    "encounter": {"encounter": {"reference": "Encounter/20001"}},
    "date": {"date": "2026-01-15"},
    "source": {"source": {"reference": "Practitioner/30001"}},
    "ordered_by": {"orderedBy": {"text": "date"}},
    "note": {"note": [{"text": "reviewed"}]},
    "entry": {"entry": [{"flag": {"text": "new"}, "item": ITEM}]},
    "entry_working_date": {"entry": [{"date": "2026-01-15", "item": ITEM}]},
    "entry_deleted": {"mode": "changes", "entry": [{"deleted": True, "item": ITEM}]},
    "empty_reason": {"emptyReason": {"text": "nil"}},
}

CASES = {
    "minimal": _list(BASE),
    "updated_by_and_updated_at": _list(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _list({**BASE, "status": s})
        for s in ("current", "retired", "entered-in-error")
    },
    **{
        f"mode_{m}": _list({**BASE, "mode": m})
        for m in ("working", "snapshot", "changes")
    },
    **{name: _list({**BASE, **extra}) for name, extra in ELEMENTS.items()},
}


@pytest.mark.parametrize("name", CASES)
def test_list_is_valid_r4(name):
    assert_valid(pb2.List, to_fhir_list_resource(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_list_resource(_list(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "List" and served["id"] == "660000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "done"}),
        ("bad mode", {"mode": "draft"}),
        ("misspelled element", {"titel": "x"}),
        ("title as list", {"title": ["a"]}),
        ("bad date", {"date": "yesterday"}),
        ("entry without item", {"entry": [{"deleted": True}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "List", "id": "660000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.List, validate=True
        )
