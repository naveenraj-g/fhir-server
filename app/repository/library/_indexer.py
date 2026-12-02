"""
FHIR Library document -> search index. The only write-side mapper.

The whole resource is stored verbatim in LibraryModel.content; this module derives
every *other* column and child row from it - exactly the values the FHIR R4 search parameters
filter on (https://www.hl7.org/fhir/R4/library.html#search), nothing more. See the
model's docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.fhir.search.values import normalize
from app.models.library import (
    REFERENCE_PARAMS,
    LibraryContextQuantity,
    LibraryIdentifier,
    LibraryReference,
    LibraryStatus,
    LibraryToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import any_typed


def index_columns(document: dict) -> dict:
    """Search columns on the resource's own row."""
    status = document.get("status")
    date = document.get("date")
    date_start, date_end = (
        period_bounds({"start": date, "end": date}) if date else (None, None)
    )
    effective_start, effective_end = period_bounds(document.get("effectivePeriod"))
    return {
        # None for an unknown code (only possible when validation is switched off)
        "status": next((s for s in LibraryStatus if s.value == status), None),
        "url": document.get("url"),
        "version": document.get("version"),
        "name": document.get("name"),
        "name_norm": normalize(document.get("name")),
        "title": document.get("title"),
        "title_norm": normalize(document.get("title")),
        "description": document.get("description"),
        "description_norm": normalize(document.get("description")),
        "publisher": document.get("publisher"),
        "publisher_norm": normalize(document.get("publisher")),
        "date_start": date_start,
        "date_end": date_end,
        "effective_start": effective_start,
        "effective_end": effective_end,
    }


def _coding_row(model, coding: dict):
    if not (coding.get("system") or coding.get("code") or coding.get("display")):
        return None
    return model(
        system=coding.get("system"),
        code=coding.get("code"),
        display_norm=normalize(coding.get("display")),
    )


def _token_rows(document: dict) -> list:
    rows: list = []
    for param in ("jurisdiction", "topic"):
        model = partial(LibraryToken, param=param, slot=0)
        for concept in document.get(param) or []:
            rows += type_rows(model, concept)

    # `type` is a single CodeableConcept (1..1)
    if document.get("type"):
        rows += type_rows(partial(LibraryToken, param="type", slot=0), document["type"])

    # `content-type` reads Attachment.contentType, a plain code: the value with no system
    for attachment in document.get("content") or []:
        content_type = (
            attachment.get("contentType") if isinstance(attachment, dict) else None
        )
        if isinstance(content_type, str) and content_type:
            rows.append(LibraryToken(param="content-type", slot=0, code=content_type))

    # useContext: the code and the value of the n-th useContext share slot n.
    for slot, context in enumerate(document.get("useContext") or [], start=1):
        context_type = partial(LibraryToken, param="context-type", slot=slot)
        row = _coding_row(context_type, context.get("code") or {})
        if row:
            rows.append(row)
        concept = context.get("valueCodeableConcept")
        if concept:
            rows += type_rows(
                partial(LibraryToken, param="context", slot=slot), concept
            )
    return rows


def _reference_rows(document: dict) -> list:
    """One row per relatedArtifact.resource, by type -> parameter: the canonical URL as written,
    plus its resolved type and id when it is a relative `Type/<id>`."""
    rows = []
    for artifact in document.get("relatedArtifact") or []:
        if not isinstance(artifact, dict):
            continue
        resource = artifact.get("resource")
        if (
            isinstance(resource, str)
            and resource
            and artifact.get("type") in REFERENCE_PARAMS
        ):
            parsed = any_typed(resource)
            rows.append(
                LibraryReference(
                    param=artifact["type"],
                    reference_reference=resource,
                    reference_type=parsed[0] if parsed else None,
                    reference_id=parsed[1] if parsed else None,
                )
            )
    return rows


def _number(quantity: dict | None):
    value = (quantity or {}).get("value")
    return value if isinstance(value, (int, float)) else None


def _context_quantity_rows(document: dict) -> list:
    """One row per useContext whose value[x] is a Quantity (a point) or a Range."""
    rows = []
    for slot, context in enumerate(document.get("useContext") or [], start=1):
        quantity = context.get("valueQuantity")
        rng = context.get("valueRange")
        if quantity:
            low = high = _number(quantity)
            unit_source = quantity
        elif rng:
            low, high = _number(rng.get("low")), _number(rng.get("high"))
            unit_source = (rng.get("low") if low is not None else rng.get("high")) or {}
        else:
            continue
        if low is None and high is None:
            continue
        rows.append(
            LibraryContextQuantity(
                slot=slot,
                quantity_low=low,
                quantity_high=high,
                quantity_system=unit_source.get("system"),
                quantity_code=unit_source.get("code"),
                quantity_unit=unit_source.get("unit"),
            )
        )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by the model's relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(LibraryIdentifier, identifier)
        ],
        "tokens": _token_rows(document),
        "context_quantities": _context_quantity_rows(document),
        "references": _reference_rows(document),
    }
