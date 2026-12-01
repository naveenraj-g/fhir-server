"""
FHIR AdverseEvent document -> search index. The only write-side mapper.

AdverseEvent's whole resource is stored verbatim in AdverseEventModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4
AdverseEvent search parameters filter on
(https://www.hl7.org/fhir/R4/adverseevent.html#search), nothing more. See AdverseEventModel's
docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.adverse_event import (
    LOCATION_TYPES,
    RECORDER_TYPES,
    REFERENCE_TYPES,
    SUBJECT_TYPES,
    AdverseEventActuality,
    AdverseEventReference,
    AdverseEventToken,
)
from app.repository._content_index import period_bounds, type_rows

from ._shared import typed


def _member(enum, code: str | None):
    """The enum member for a code; None for a missing or unknown one."""
    return next((m for m in enum if m.value == code), None)


def _point(value: str | None):
    """The half-open range a dateTime covers at its written precision, or (None, None)."""
    return period_bounds({"start": value, "end": value}) if value else (None, None)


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
    """Search columns on the adverse event row itself."""
    date_start, date_end = _point(document.get("date"))
    return {
        "actuality": _member(AdverseEventActuality, document.get("actuality")),
        "date_start": date_start,
        "date_end": date_end,
        **_ref_columns("subject", document.get("subject"), SUBJECT_TYPES),
        **_ref_columns("location", document.get("location"), LOCATION_TYPES),
        **_ref_columns("recorder", document.get("recorder"), RECORDER_TYPES),
    }


def _token_rows(document: dict) -> list:
    concepts = [
        *(("category", concept) for concept in document.get("category") or []),
        ("event", document.get("event")),
        ("seriousness", document.get("seriousness")),
        ("severity", document.get("severity")),
    ]
    return [
        row
        for param, concept in concepts
        if concept
        for row in type_rows(partial(AdverseEventToken, param=param), concept)
    ]


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return AdverseEventReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def _reference_rows(document: dict) -> list:
    found = [
        *(
            _reference_row("resultingcondition", ref)
            for ref in document.get("resultingCondition") or []
        ),
        *(_reference_row("study", ref) for ref in document.get("study") or []),
        *(
            _reference_row("substance", entity.get("instance"))
            for entity in document.get("suspectEntity") or []
        ),
    ]
    return [row for row in found if row is not None]


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by AdverseEventModel relationship name."""
    return {
        "tokens": _token_rows(document),
        "references": _reference_rows(document),
    }
