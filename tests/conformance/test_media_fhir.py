"""FHIR R4 conformance for `to_fhir_media()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Media is stored content-based: the resource lives whole in MediaModel.content, and
to_fhir_media() only stamps `id` and `meta` onto it. So each case below is a `content` document
as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.media import to_fhir_media
from app.models.media import MediaModel
from tests.integration.media.support import full_body, media_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.media_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in media_body().items() if k != "resourceType"}
IDS = {
    "patient": 10001,
    "encounter": 20001,
    "practitioner": 30001,
    "organization": 190001,
    "order": 80000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _media(content: dict, **overrides) -> MediaModel:
    fields = {
        "media_id": 760000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return MediaModel(**fields)


CASES = {
    "minimal": _media(BASE),
    "full": _media(FULL),
    "created_period": _media({**BASE, "createdPeriod": {"start": "2026-01-01"}}),
    "updated_by_and_updated_at": _media(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _media({**BASE, "status": s})
        for s in (
            "preparation",
            "in-progress",
            "not-done",
            "on-hold",
            "stopped",
            "completed",
            "entered-in-error",
            "unknown",
        )
    },
    # every optional element of the full document on its own
    **{
        f"element_{name}": _media({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_media_is_valid_r4(name):
    assert_valid(pb2.Media, to_fhir_media(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_media(_media(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "Media" and served["id"] == "760000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "done"}),
        ("missing status", _without("status")),
        ("missing content", _without("content")),
        ("misspelled element", {**BASE, "stauts": "completed"}),
        ("content as a string", {**BASE, "content": "photo.jpg"}),
        ("subject as a string", {**BASE, "subject": "Patient/1"}),
        ("zero height", {**BASE, "height": 0}),
        ("bad issued", {**BASE, "issued": "yesterday"}),
        ("type as a string", {**BASE, "type": "image"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Media", "id": "760000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Media, validate=True
        )
