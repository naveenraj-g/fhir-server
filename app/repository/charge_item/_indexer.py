"""
FHIR ChargeItem document -> search index. The only write-side mapper.

ChargeItem's whole resource is stored verbatim in ChargeItemModel.content; this module derives
every *other* column and child row from it - exactly the values the FHIR R4 ChargeItem search
parameters filter on (https://www.hl7.org/fhir/R4/chargeitem.html#search), nothing more. See
ChargeItemModel's docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.charge_item import (
    CONTEXT_TYPES,
    CURRENCY_SYSTEM,
    ENTERER_TYPES,
    ORGANIZATION_TYPES,
    REFERENCE_TYPES,
    SUBJECT_TYPES,
    ChargeItemIdentifier,
    ChargeItemReference,
    ChargeItemToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


def _point(value: str | None):
    """The half-open range a dateTime covers at its written precision, or (None, None)."""
    return period_bounds({"start": value, "end": value}) if value else (None, None)


def _occurrence_bounds(document: dict):
    """The range occurrence[x] covers: a dateTime as the range of its precision, a Period from
    its start to the instant after its end (NULL = open), a Timing from its earliest event to
    the instant after its latest (else its `repeat.boundsPeriod`)."""
    if document.get("occurrenceDateTime"):
        return _point(document["occurrenceDateTime"])
    if document.get("occurrencePeriod"):
        return period_bounds(document["occurrencePeriod"])
    timing = document.get("occurrenceTiming")
    if timing:
        bounds = [_point(event) for event in timing.get("event") or []]
        starts = [start for start, _ in bounds if start]
        if starts:
            return min(starts), max(end for _, end in bounds if end)
        period = (timing.get("repeat") or {}).get("boundsPeriod")
        return period_bounds(period) if period else (None, None)
    return None, None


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
    """Search columns on the charge item row itself."""
    occurrence_start, occurrence_end = _occurrence_bounds(document)
    entered_start, entered_end = _point(document.get("enteredDate"))
    quantity = document.get("quantity") or {}
    price = document.get("priceOverride") or {}
    currency = price.get("currency")
    return {
        "occurrence_start": occurrence_start,
        "occurrence_end": occurrence_end,
        "entered_start": entered_start,
        "entered_end": entered_end,
        "factor_override": document.get("factorOverride"),
        "quantity_value": quantity.get("value"),
        "quantity_system": quantity.get("system"),
        "quantity_code": quantity.get("code"),
        "quantity_unit": quantity.get("unit"),
        "price_value": price.get("value"),
        "price_system": CURRENCY_SYSTEM if currency else None,
        "price_code": currency,
        **_ref_columns("subject", document.get("subject"), SUBJECT_TYPES),
        **_ref_columns("context", document.get("context"), CONTEXT_TYPES),
        **_ref_columns("enterer", document.get("enterer"), ENTERER_TYPES),
        **_ref_columns(
            "performing_organization",
            document.get("performingOrganization"),
            ORGANIZATION_TYPES,
        ),
        **_ref_columns(
            "requesting_organization",
            document.get("requestingOrganization"),
            ORGANIZATION_TYPES,
        ),
    }


def _concept(param: str, concept: dict | None) -> list:
    return type_rows(partial(ChargeItemToken, param=param), concept) if concept else []


def _token_rows(document: dict) -> list:
    rows = _concept("code", document.get("code"))
    for performer in document.get("performer") or []:
        rows += _concept("performer-function", performer.get("function"))
    return rows


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return ChargeItemReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def _reference_rows(document: dict) -> list:
    found = [_reference_row("account", a) for a in document.get("account") or []]
    found += [
        _reference_row("performer-actor", p.get("actor"))
        for p in document.get("performer") or []
    ]
    found += [_reference_row("service", s) for s in document.get("service") or []]
    return [row for row in found if row is not None]


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by ChargeItemModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(ChargeItemIdentifier, identifier)
        ],
        "tokens": _token_rows(document),
        "references": _reference_rows(document),
    }
