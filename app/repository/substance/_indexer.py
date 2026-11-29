"""
FHIR Substance document -> search index. The only write-side mapper.

Substance's whole resource is stored verbatim in SubstanceModel.content; this module derives
every *other* column and child row from it - exactly the values the FHIR R4 Substance search
parameters filter on (https://www.hl7.org/fhir/R4/substance.html#search), nothing more. See
SubstanceModel's docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from functools import partial

from app.models.substance import (
    SUBSTANCE_REFERENCE_TYPES,
    SubstanceContainerIdentifier,
    SubstanceIdentifier,
    SubstanceInstance,
    SubstanceReference,
    SubstanceStatus,
    SubstanceToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


def _status(code: str | None) -> SubstanceStatus | None:
    """The enum member for a status code; None for an unknown one (only possible when
    validation is switched off), which the column cannot hold."""
    return next((s for s in SubstanceStatus if s.value == code), None)


def index_columns(document: dict) -> dict:
    """Search columns on the substance row itself."""
    return {"status": _status(document.get("status"))}


def _concept(param: str, concept: dict | None) -> list:
    return type_rows(partial(SubstanceToken, param=param), concept) if concept else []


def _token_rows(document: dict) -> list:
    rows = []
    for category in document.get("category") or []:
        rows += _concept("category", category)
    rows += _concept("code", document.get("code"))
    for ingredient in document.get("ingredient") or []:
        rows += _concept("code", (ingredient or {}).get("substanceCodeableConcept"))
    return rows


def _decimal(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:  # the validator rejects a non-number before we get here
        return None


def _instance_rows(document: dict) -> list:
    rows = []
    for instance in document.get("instance") or []:
        expiry = instance.get("expiry")
        quantity = instance.get("quantity") or {}
        value = _decimal(quantity.get("value"))
        if not expiry and value is None:
            continue
        start, end = (
            period_bounds({"start": expiry, "end": expiry}) if expiry else (None, None)
        )
        rows.append(
            SubstanceInstance(
                expiry_start=start,
                expiry_end=end,
                quantity_value=value,
                quantity_system=quantity.get("system"),
                quantity_code=quantity.get("code"),
                quantity_unit=quantity.get("unit"),
            )
        )
    return rows


def _reference_rows(document: dict) -> list:
    """One index row per ingredient.substanceReference that has a `reference` or an
    `identifier` (display-only cannot be matched by a reference search)."""
    rows = []
    for ingredient in document.get("ingredient") or []:
        ref = (ingredient or {}).get("substanceReference") or {}
        reference = ref.get("reference")
        identifier = ref.get("identifier") or {}
        if not (reference or identifier.get("value")):
            continue
        parsed = typed(reference, SUBSTANCE_REFERENCE_TYPES)
        rows.append(
            SubstanceReference(
                reference_reference=reference,
                reference_type=parsed[0] if parsed else None,
                reference_id=parsed[1] if parsed else None,
                reference_identifier_system=identifier.get("system"),
                reference_identifier_value=identifier.get("value"),
            )
        )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by SubstanceModel relationship name."""
    return {
        "identifiers": [
            r
            for i in document.get("identifier") or []
            for r in identifier_rows(SubstanceIdentifier, i)
        ],
        "container_identifiers": [
            r
            for instance in document.get("instance") or []
            if instance.get("identifier")
            for r in identifier_rows(
                SubstanceContainerIdentifier, instance["identifier"]
            )
        ],
        "tokens": _token_rows(document),
        "instances": _instance_rows(document),
        "references": _reference_rows(document),
    }
