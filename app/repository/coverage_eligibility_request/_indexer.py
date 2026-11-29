"""
FHIR CoverageEligibilityRequest document -> search index. The only write-side mapper.

The whole resource is stored verbatim in CoverageEligibilityRequestModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4 search
parameters filter on (https://www.hl7.org/fhir/R4/coverageeligibilityrequest.html#search),
nothing more. See the model's docstring for the parameter -> storage table; the shared builders
are in app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.models.coverage_eligibility_request import (
    ENTERER_TYPES,
    FACILITY_TYPES,
    PATIENT_TYPES,
    PROVIDER_TYPES,
    CoverageEligibilityRequestIdentifier,
    CoverageEligibilityRequestStatus,
)
from app.repository._content_index import identifier_rows, period_bounds

from ._shared import typed


def _status(code: str | None) -> CoverageEligibilityRequestStatus | None:
    """The enum member; None for an unknown code, which the column cannot hold. The native
    validator lets an unknown status through (HL7's JSON schema lists no codes for it), so such
    a value is stored in `content` and not indexed."""
    return next((s for s in CoverageEligibilityRequestStatus if s.value == code), None)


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
    """Search columns on the resource's own row."""
    created = document.get("created")
    start, end = (
        period_bounds({"start": created, "end": created}) if created else (None, None)
    )
    return {
        "status": _status(document.get("status")),
        "created_start": start,
        "created_end": end,
        **_ref_columns("patient", document.get("patient"), PATIENT_TYPES),
        **_ref_columns("enterer", document.get("enterer"), ENTERER_TYPES),
        **_ref_columns("provider", document.get("provider"), PROVIDER_TYPES),
        **_ref_columns("facility", document.get("facility"), FACILITY_TYPES),
    }


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by the model's relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(CoverageEligibilityRequestIdentifier, identifier)
        ],
    }
