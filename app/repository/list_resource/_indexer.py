"""
FHIR List document -> search index. The only write-side mapper.

List's whole resource is stored verbatim in ListModel.content; this module derives every *other*
column and child row from it - exactly the values the FHIR R4 List search parameters filter on
(https://www.hl7.org/fhir/R4/list.html#search), nothing more. See ListModel's docstring for the
parameter -> storage table; the shared builders are in app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.fhir.search import normalize
from app.models.list_resource import (
    ENCOUNTER_TYPES,
    ITEM_TYPES,
    SOURCE_TYPES,
    SUBJECT_TYPES,
    ListIdentifier,
    ListItem,
    ListNote,
    ListStatus,
    ListToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


def _status(code: str | None) -> ListStatus | None:
    """The enum member; None for an unknown code (only possible when validation is switched
    off), which the column cannot hold."""
    return next((s for s in ListStatus if s.value == code), None)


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
    """Search columns on the list row itself."""
    date = document.get("date")
    start, end = period_bounds({"start": date, "end": date}) if date else (None, None)
    title = document.get("title")
    return {
        "status": _status(document.get("status")),
        "date_start": start,
        "date_end": end,
        "title": title,
        "title_norm": normalize(title),
        **_ref_columns("subject", document.get("subject"), SUBJECT_TYPES),
        **_ref_columns("encounter", document.get("encounter"), ENCOUNTER_TYPES),
        **_ref_columns("source", document.get("source"), SOURCE_TYPES),
    }


def _token_rows(document: dict) -> list:
    rows = []
    for param, element in (("code", "code"), ("empty-reason", "emptyReason")):
        if concept := document.get(element):
            rows += type_rows(partial(ListToken, param=param), concept)
    return rows


def _item_rows(document: dict) -> list:
    rows = []
    for entry in document.get("entry") or []:
        ref = entry.get("item") or {}
        reference = ref.get("reference")
        identifier = ref.get("identifier") or {}
        if not (reference or identifier.get("value")):
            continue
        parsed = typed(reference, ITEM_TYPES)
        rows.append(
            ListItem(
                reference_reference=reference,
                reference_type=parsed[0] if parsed else None,
                reference_id=parsed[1] if parsed else None,
                reference_identifier_system=identifier.get("system"),
                reference_identifier_value=identifier.get("value"),
            )
        )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by ListModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(ListIdentifier, identifier)
        ],
        "tokens": _token_rows(document),
        "items": _item_rows(document),
        "notes": [
            ListNote(text=note["text"], text_norm=normalize(note["text"]))
            for note in document.get("note") or []
            if note.get("text")
        ],
    }
