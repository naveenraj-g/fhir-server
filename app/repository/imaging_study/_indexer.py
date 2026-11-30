"""
FHIR ImagingStudy document -> search index. The only write-side mapper.

ImagingStudy's whole resource is stored verbatim in ImagingStudyModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4 ImagingStudy
search parameters filter on (https://www.hl7.org/fhir/R4/imagingstudy.html#search), nothing more.
See ImagingStudyModel's docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.imaging_study import (
    ENCOUNTER_TYPES,
    REFERENCE_TYPES,
    REFERRER_TYPES,
    SUBJECT_TYPES,
    ImagingStudyIdentifier,
    ImagingStudyReference,
    ImagingStudyStatus,
    ImagingStudyToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


def _status(code: str | None) -> ImagingStudyStatus | None:
    """The enum member for a status code; None for a missing or unknown one."""
    return next((m for m in ImagingStudyStatus if m.value == code), None)


def _ref_columns(prefix: str, ref: dict | None, allowed: tuple[str, ...]) -> dict:
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    parsed = typed(reference, allowed)
    return {
        f"{prefix}_reference": reference,
        f"{prefix}_type": parsed[0] if parsed else None,
        f"{prefix}_id": parsed[1] if parsed else None,
        f"{prefix}_identifier_system": identifier.get("system"),
        f"{prefix}_identifier_value": identifier.get("value"),
    }


def index_columns(document: dict) -> dict:
    """Search columns on the imaging study row itself."""
    started = document.get("started")
    start, end = (
        period_bounds({"start": started, "end": started}) if started else (None, None)
    )
    return {
        "status": _status(document.get("status")),
        "started_start": start,
        "started_end": end,
        **_ref_columns("subject", document.get("subject"), SUBJECT_TYPES),
        **_ref_columns("encounter", document.get("encounter"), ENCOUNTER_TYPES),
        **_ref_columns("referrer", document.get("referrer"), REFERRER_TYPES),
    }


def _concept(param: str, concept: dict | None) -> list:
    return (
        type_rows(partial(ImagingStudyToken, param=param), concept) if concept else []
    )


def _coding(param: str, coding: dict | None) -> list:
    """A bare Coding is indexed like a concept with that one coding."""
    return _concept(param, {"coding": [coding]}) if coding else []


def _uid(param: str, uid: str | None) -> list:
    return [ImagingStudyToken(param=param, code=uid)] if uid else []


def _token_rows(document: dict) -> list:
    rows = []
    for reason in document.get("reasonCode") or []:
        rows += _concept("reason", reason)
    for series in document.get("series") or []:
        rows += _uid("series", series.get("uid"))
        rows += _coding("modality", series.get("modality"))
        rows += _coding("bodysite", series.get("bodySite"))
        for instance in series.get("instance") or []:
            rows += _uid("instance", instance.get("uid"))
            rows += _coding("dicom-class", instance.get("sopClass"))
    return rows


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return ImagingStudyReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def _reference_rows(document: dict) -> list:
    series_list = document.get("series") or []
    found = [_reference_row("basedon", r) for r in document.get("basedOn") or []]
    found += [
        _reference_row("interpreter", r) for r in document.get("interpreter") or []
    ]
    found += [_reference_row("endpoint", r) for r in document.get("endpoint") or []]
    for series in series_list:
        found += [_reference_row("endpoint", r) for r in series.get("endpoint") or []]
        found += [
            _reference_row("performer", p.get("actor"))
            for p in series.get("performer") or []
        ]
    return [row for row in found if row is not None]


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by ImagingStudyModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(ImagingStudyIdentifier, identifier)
        ],
        "tokens": _token_rows(document),
        "references": _reference_rows(document),
    }
