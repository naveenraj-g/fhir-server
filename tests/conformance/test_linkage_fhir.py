"""FHIR R4 conformance for `to_fhir_linkage()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Linkage is stored content-based: the resource lives whole in LinkageModel.content, and
to_fhir_linkage() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.linkage import to_fhir_linkage
from app.models.linkage import LinkageModel
from tests.integration.linkage.support import full_body, item, linkage_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.linkage_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in linkage_body().items() if k != "resourceType"}
IDS = {"practitioner": 30001, "organization": 190001, "patient": 10001}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}
TYPES = ("source", "alternate", "historical")
PATIENT = {"reference": "Patient/10001"}


def _linkage(content: dict, **overrides) -> LinkageModel:
    fields = {
        "linkage_id": 950000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return LinkageModel(**fields)


CASES = {
    "minimal": _linkage(BASE),
    "full": _linkage(FULL),
    "updated_by_and_updated_at": _linkage(BASE, updated_by="u-2", updated_at=D),
    **{f"item_{t}": _linkage({"item": [item(t, PATIENT)]}) for t in TYPES},
    # every optional element of the full document on its own
    **{
        f"element_{name}": _linkage({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_linkage_is_valid_r4(name):
    assert_valid(pb2.Linkage, to_fhir_linkage(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_linkage(_linkage(FULL))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == FULL
    assert served["resourceType"] == "Linkage"
    assert served["id"] == "950000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("missing item", {}),
        ("item without a type", {"item": [{"resource": PATIENT}]}),
        ("item without a resource", {"item": [{"type": "source"}]}),
        ("bad item type", {"item": [item("maybe", PATIENT)]}),
        ("misspelled element", {**BASE, "topicName": "x"}),
        ("author as a list", {**BASE, "author": [PATIENT]}),
        ("item as an object", {"item": item("source", PATIENT)}),
        ("active as a string", {**BASE, "active": "yes"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Linkage", "id": "950000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Linkage, validate=True
        )
