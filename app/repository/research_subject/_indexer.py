"""
FHIR ResearchSubject document -> search index. The only write-side mapper.

ResearchSubject's whole resource is stored verbatim in ResearchSubjectModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4
ResearchSubject search parameters filter on
(https://www.hl7.org/fhir/R4/researchsubject.html#search), nothing more. See
ResearchSubjectModel's docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.models.research_subject import (
    INDIVIDUAL_TYPES,
    STUDY_TYPES,
    ResearchSubjectIdentifier,
    ResearchSubjectStatus,
)
from app.repository._content_index import identifier_rows, period_bounds

from ._shared import typed


def _status(code: str | None) -> ResearchSubjectStatus | None:
    """The enum member; None for an unknown code (only possible when validation is switched
    off), which the column cannot hold."""
    return next((s for s in ResearchSubjectStatus if s.value == code), None)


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
    """Search columns on the research subject row itself."""
    period = document.get("period")
    start, end = period_bounds(period) if period else (None, None)
    return {
        "status": _status(document.get("status")),
        "period_start": start,
        "period_end": end,
        **_ref_columns("study", document.get("study"), STUDY_TYPES),
        **_ref_columns("individual", document.get("individual"), INDIVIDUAL_TYPES),
    }


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by ResearchSubjectModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(ResearchSubjectIdentifier, identifier)
        ],
    }
