"""
FHIR NutritionOrder document -> search index. The only write-side mapper.

NutritionOrder's whole resource is stored verbatim in NutritionOrderModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4
NutritionOrder search parameters filter on
(https://www.hl7.org/fhir/R4/nutritionorder.html#search), nothing more. See
NutritionOrderModel's docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.nutrition_order import (
    ENCOUNTER_TYPES,
    ORDERER_TYPES,
    PATIENT_TYPES,
    REFERENCE_TYPES,
    NutritionOrderIdentifier,
    NutritionOrderInstantiatesUri,
    NutritionOrderReference,
    NutritionOrderStatus,
    NutritionOrderToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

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
    """Search columns on the nutrition order row itself."""
    date_start, date_end = _point(document.get("dateTime"))
    return {
        "status": _member(NutritionOrderStatus, document.get("status")),
        "date_start": date_start,
        "date_end": date_end,
        **_ref_columns("patient", document.get("patient"), PATIENT_TYPES),
        **_ref_columns("encounter", document.get("encounter"), ENCOUNTER_TYPES),
        **_ref_columns("orderer", document.get("orderer"), ORDERER_TYPES),
    }


def _token_rows(document: dict) -> list:
    formula = document.get("enteralFormula") or {}
    concepts = [
        ("formula", formula.get("baseFormulaType")),
        ("additive", formula.get("additiveType")),
        *(
            ("oraldiet", concept)
            for concept in (document.get("oralDiet") or {}).get("type") or []
        ),
        *(
            ("supplement", supplement.get("type"))
            for supplement in document.get("supplement") or []
        ),
    ]
    return [
        row
        for param, concept in concepts
        if concept
        for row in type_rows(partial(NutritionOrderToken, param=param), concept)
    ]


def _canonical_rows(document: dict) -> list:
    """instantiatesCanonical is a list of canonical URLs (strings), not References."""
    param = "instantiates-canonical"
    rows = []
    for canonical in document.get("instantiatesCanonical") or []:
        if not canonical:
            continue
        parsed = typed(canonical, REFERENCE_TYPES[param])
        rows.append(
            NutritionOrderReference(
                param=param,
                reference_reference=canonical,
                reference_type=parsed[0] if parsed else None,
                reference_id=parsed[1] if parsed else None,
            )
        )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by NutritionOrderModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(NutritionOrderIdentifier, identifier)
        ],
        "tokens": _token_rows(document),
        "references": _canonical_rows(document),
        "instantiates_uris": [
            NutritionOrderInstantiatesUri(uri=uri)
            for uri in document.get("instantiatesUri") or []
            if uri
        ],
    }
