"""
FHIR SupplyRequest document -> search index. The only write-side mapper.

SupplyRequest's whole resource is stored verbatim in SupplyRequestModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4
SupplyRequest search parameters filter on
(https://www.hl7.org/fhir/R4/supplyrequest.html#search), nothing more. See SupplyRequestModel's
docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.supply_request import (
    REFERENCE_TYPES,
    REQUESTER_TYPES,
    SUBJECT_TYPES,
    SupplyRequestIdentifier,
    SupplyRequestReference,
    SupplyRequestStatus,
    SupplyRequestToken,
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
    """Search columns on the supply request row itself."""
    authored_start, authored_end = _point(document.get("authoredOn"))
    return {
        "status": _member(SupplyRequestStatus, document.get("status")),
        "authored_start": authored_start,
        "authored_end": authored_end,
        **_ref_columns("requester", document.get("requester"), REQUESTER_TYPES),
        **_ref_columns("deliver_to", document.get("deliverTo"), SUBJECT_TYPES),
    }


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return SupplyRequestReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by SupplyRequestModel relationship name."""
    concept = document.get("category")
    suppliers = [
        _reference_row("supplier", ref) for ref in document.get("supplier") or []
    ]
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(SupplyRequestIdentifier, identifier)
        ],
        "tokens": type_rows(partial(SupplyRequestToken, param="category"), concept)
        if concept
        else [],
        "references": [row for row in suppliers if row is not None],
    }
