"""
FHIR SupplyDelivery document -> search index. The only write-side mapper.

SupplyDelivery's whole resource is stored verbatim in SupplyDeliveryModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4
SupplyDelivery search parameters filter on
(https://www.hl7.org/fhir/R4/supplydelivery.html#search), nothing more. See SupplyDeliveryModel's
docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.models.supply_delivery import (
    PATIENT_TYPES,
    REFERENCE_TYPES,
    SUPPLIER_TYPES,
    SupplyDeliveryIdentifier,
    SupplyDeliveryReference,
    SupplyDeliveryStatus,
)
from app.repository._content_index import identifier_rows

from ._shared import typed


def _member(enum, code: str | None):
    """The enum member for a code; None for a missing or unknown one."""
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
    """Search columns on the supply delivery row itself."""
    return {
        "status": _member(SupplyDeliveryStatus, document.get("status")),
        **_ref_columns("patient", document.get("patient"), PATIENT_TYPES),
        **_ref_columns("supplier", document.get("supplier"), SUPPLIER_TYPES),
    }


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return SupplyDeliveryReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by SupplyDeliveryModel relationship name."""
    receivers = [
        _reference_row("receiver", ref) for ref in document.get("receiver") or []
    ]
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(SupplyDeliveryIdentifier, identifier)
        ],
        "references": [row for row in receivers if row is not None],
    }
