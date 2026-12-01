"""
FHIR VisionPrescription document -> search index. The only write-side mapper.

VisionPrescription's whole resource is stored verbatim in VisionPrescriptionModel.content; this
module derives every *other* column and child row from it - exactly the values the FHIR R4
VisionPrescription search parameters filter on
(https://www.hl7.org/fhir/R4/visionprescription.html#search), nothing more. See
VisionPrescriptionModel's docstring for the parameter -> storage table; the shared builders are
in app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.models.vision_prescription import (
    ENCOUNTER_TYPES,
    PATIENT_TYPES,
    PRESCRIBER_TYPES,
    VisionPrescriptionIdentifier,
    VisionPrescriptionStatus,
)
from app.repository._content_index import identifier_rows, period_bounds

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
    """Search columns on the vision prescription row itself."""
    date_start, date_end = _point(document.get("dateWritten"))
    return {
        "status": _member(VisionPrescriptionStatus, document.get("status")),
        "date_start": date_start,
        "date_end": date_end,
        **_ref_columns("patient", document.get("patient"), PATIENT_TYPES),
        **_ref_columns("encounter", document.get("encounter"), ENCOUNTER_TYPES),
        **_ref_columns("prescriber", document.get("prescriber"), PRESCRIBER_TYPES),
    }


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by VisionPrescriptionModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(VisionPrescriptionIdentifier, identifier)
        ],
    }
