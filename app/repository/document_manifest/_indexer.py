"""
FHIR DocumentManifest document -> search index. The only write-side mapper.

DocumentManifest's whole resource is stored verbatim in DocumentManifestModel.content; this
module derives every *other* column and child row from it - exactly the values the FHIR R4
DocumentManifest search parameters filter on
(https://www.hl7.org/fhir/R4/documentmanifest.html#search), nothing more. See
DocumentManifestModel's docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.fhir.search import normalize
from app.models.document_manifest import (
    REFERENCE_TYPES,
    SUBJECT_TYPES,
    DocumentManifestIdentifier,
    DocumentManifestReference,
    DocumentManifestStatus,
    DocumentManifestToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


def _member(enum, code: str | None):
    """The enum member for a code; None for an unknown one, which the column cannot hold (the
    native validator lets an unknown `status` through, so it is stored and not indexed)."""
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
    """Search columns on the document manifest row itself."""
    created = document.get("created")
    start, end = (
        period_bounds({"start": created, "end": created}) if created else (None, None)
    )
    description = document.get("description")
    return {
        "status": _member(DocumentManifestStatus, document.get("status")),
        "created_start": start,
        "created_end": end,
        "description": description,
        "description_norm": normalize(description),
        "source": document.get("source"),
        **_ref_columns("subject", document.get("subject"), SUBJECT_TYPES),
    }


def _identifier_rows(document: dict) -> list:
    rows = []
    identifiers = [
        document.get("masterIdentifier"),
        *(document.get("identifier") or []),
    ]
    for identifier in identifiers:
        if identifier:
            rows += identifier_rows(
                partial(DocumentManifestIdentifier, param="identifier"), identifier
            )
    for related in document.get("related") or []:
        if related.get("identifier"):
            rows += identifier_rows(
                partial(DocumentManifestIdentifier, param="related-id"),
                related["identifier"],
            )
    return rows


def _token_rows(document: dict) -> list:
    concept = document.get("type")
    if not concept:
        return []
    return type_rows(partial(DocumentManifestToken, param="type"), concept)


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return DocumentManifestReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def _reference_rows(document: dict) -> list:
    found = [_reference_row("author", a) for a in document.get("author") or []]
    found += [_reference_row("recipient", r) for r in document.get("recipient") or []]
    found += [_reference_row("item", c) for c in document.get("content") or []]
    found += [
        _reference_row("related-ref", r.get("ref"))
        for r in document.get("related") or []
    ]
    return [row for row in found if row is not None]


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by DocumentManifestModel relationship name."""
    return {
        "identifiers": _identifier_rows(document),
        "tokens": _token_rows(document),
        "references": _reference_rows(document),
    }
