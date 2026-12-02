"""
FHIR Basic document -> search index. The only write-side mapper.

Basic's whole resource is stored verbatim in BasicModel.content; this module derives every
*other* column and child row from it - exactly the values the FHIR R4 Basic search parameters
filter on (https://www.hl7.org/fhir/R4/basic.html#search), nothing more. See BasicModel's
docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.models.basic import (
    AUTHOR_TYPES,
    SUBJECT_TYPES,
    BasicCode,
    BasicIdentifier,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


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
    """Search columns on the basic row itself."""
    created = document.get("created")
    start, end = (
        period_bounds({"start": created, "end": created}) if created else (None, None)
    )
    return {
        "created_start": start,
        "created_end": end,
        **_ref_columns("subject", document.get("subject"), SUBJECT_TYPES),
        **_ref_columns("author", document.get("author"), AUTHOR_TYPES),
    }


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by BasicModel relationship name."""
    identifiers = []
    for identifier in document.get("identifier") or []:
        identifiers += identifier_rows(BasicIdentifier, identifier)
    code = document.get("code")
    return {
        "identifiers": identifiers,
        "codes": type_rows(BasicCode, code) if code else [],
    }
