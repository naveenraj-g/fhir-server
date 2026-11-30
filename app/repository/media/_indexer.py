"""
FHIR Media document -> search index. The only write-side mapper.

Media's whole resource is stored verbatim in MediaModel.content; this module derives every
*other* column and child row from it - exactly the values the FHIR R4 Media search parameters
filter on (https://www.hl7.org/fhir/R4/media.html#search), nothing more. See MediaModel's
docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.media import (
    DEVICE_TYPES,
    ENCOUNTER_TYPES,
    OPERATOR_TYPES,
    REFERENCE_TYPES,
    SUBJECT_TYPES,
    MediaIdentifier,
    MediaReference,
    MediaStatus,
    MediaToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed

# token search parameter -> the CodeableConcept element it reads
_TOKENS = {"type": "type", "modality": "modality", "view": "view", "site": "bodySite"}


def _status(code: str | None) -> MediaStatus | None:
    """The enum member for a status code; None for a missing or unknown one."""
    return next((m for m in MediaStatus if m.value == code), None)


def _created_bounds(document: dict):
    """The range created[x] covers: a dateTime as the range of its precision, a Period from its
    start to the instant after its end (NULL = open)."""
    created = document.get("createdDateTime")
    if created:
        return period_bounds({"start": created, "end": created})
    period = document.get("createdPeriod")
    return period_bounds(period) if period else (None, None)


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
    """Search columns on the media row itself."""
    start, end = _created_bounds(document)
    return {
        "status": _status(document.get("status")),
        "created_start": start,
        "created_end": end,
        **_ref_columns("subject", document.get("subject"), SUBJECT_TYPES),
        **_ref_columns("encounter", document.get("encounter"), ENCOUNTER_TYPES),
        **_ref_columns("operator", document.get("operator"), OPERATOR_TYPES),
        **_ref_columns("device", document.get("device"), DEVICE_TYPES),
    }


def _token_rows(document: dict) -> list:
    return [
        row
        for param, element in _TOKENS.items()
        if document.get(element)
        for row in type_rows(partial(MediaToken, param=param), document[element])
    ]


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return MediaReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by MediaModel relationship name."""
    found = [_reference_row("based-on", r) for r in document.get("basedOn") or []]
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(MediaIdentifier, identifier)
        ],
        "tokens": _token_rows(document),
        "references": [row for row in found if row is not None],
    }
