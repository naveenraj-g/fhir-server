"""
FHIR Composition document -> search index. The only write-side mapper.

Composition's whole resource is stored verbatim in CompositionModel.content; this module derives
every *other* column and child row from it - exactly the values the FHIR R4 Composition search
parameters filter on (https://www.hl7.org/fhir/R4/composition.html#search), nothing more. See
CompositionModel's docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.fhir.search import normalize
from app.models.composition import (
    ENCOUNTER_TYPES,
    REFERENCE_TYPES,
    RELATED_TYPES,
    SUBJECT_TYPES,
    CompositionConfidentiality,
    CompositionEvent,
    CompositionIdentifier,
    CompositionReference,
    CompositionRelatesTo,
    CompositionStatus,
    CompositionToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


def _member(enum, code: str | None):
    """The enum member for a code; None for an unknown one, which the column cannot hold. The
    native validator lets an unknown `confidentiality` through (HL7's JSON schema lists no codes
    for it), so such a value is stored in `content` and not indexed."""
    return next((m for m in enum if m.value == code), None)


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
    """Search columns on the composition row itself."""
    date = document.get("date")
    start, end = period_bounds({"start": date, "end": date}) if date else (None, None)
    title = document.get("title")
    return {
        "status": _member(CompositionStatus, document.get("status")),
        "confidentiality": _member(
            CompositionConfidentiality, document.get("confidentiality")
        ),
        "date_start": start,
        "date_end": end,
        "title": title,
        "title_norm": normalize(title),
        **_ref_columns("subject", document.get("subject"), SUBJECT_TYPES),
        **_ref_columns("encounter", document.get("encounter"), ENCOUNTER_TYPES),
    }


def _concept(param: str, concept: dict | None) -> list:
    return type_rows(partial(CompositionToken, param=param), concept) if concept else []


def _token_rows(document: dict) -> list:
    rows = _concept("type", document.get("type"))
    for category in document.get("category") or []:
        rows += _concept("category", category)
    for event in document.get("event") or []:
        for code in event.get("code") or []:
            rows += _concept("context", code)
    for section in document.get("section") or []:
        rows += _concept("section", section.get("code"))
    return rows


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return CompositionReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def _reference_rows(document: dict) -> list:
    found = [
        _reference_row("attester", a.get("party"))
        for a in document.get("attester") or []
    ]
    found += [_reference_row("author", a) for a in document.get("author") or []]
    found += [
        _reference_row("entry", entry)
        for section in document.get("section") or []
        for entry in section.get("entry") or []
    ]
    return [row for row in found if row is not None]


def _event_rows(document: dict) -> list:
    rows = []
    for event in document.get("event") or []:
        period = event.get("period")
        if period:
            start, end = period_bounds(period)
            rows.append(CompositionEvent(period_start=start, period_end=end))
    return rows


def _identifier_values(**columns):
    """identifier_rows() builds rows with the plain identifier column names."""
    return CompositionRelatesTo(
        **{f"identifier_{name}": value for name, value in columns.items()}
    )


def _relation_rows(document: dict) -> list:
    rows = []
    for relation in document.get("relatesTo") or []:
        if relation.get("targetIdentifier"):
            rows += identifier_rows(_identifier_values, relation["targetIdentifier"])
        ref = relation.get("targetReference") or {}
        reference = ref.get("reference")
        identifier = ref.get("identifier") or {}
        if reference or identifier.get("value"):
            parsed = typed(reference, RELATED_TYPES)
            rows.append(
                CompositionRelatesTo(
                    reference_reference=reference,
                    reference_type=parsed[0] if parsed else None,
                    reference_id=parsed[1] if parsed else None,
                    reference_identifier_system=identifier.get("system"),
                    reference_identifier_value=identifier.get("value"),
                )
            )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by CompositionModel relationship name."""
    identifier = document.get("identifier")
    return {
        "identifiers": (
            identifier_rows(CompositionIdentifier, identifier) if identifier else []
        ),
        "tokens": _token_rows(document),
        "references": _reference_rows(document),
        "events": _event_rows(document),
        "relations": _relation_rows(document),
    }
