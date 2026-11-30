"""
FHIR ExplanationOfBenefit document -> search index. The only write-side mapper.

ExplanationOfBenefit's whole resource is stored verbatim in ExplanationOfBenefitModel.content;
this module derives every *other* column and child row from it - exactly the values the FHIR R4
ExplanationOfBenefit search parameters filter on
(https://www.hl7.org/fhir/R4/explanationofbenefit.html#search), nothing more. See
ExplanationOfBenefitModel's docstring for the parameter -> storage table; the shared builders are
in app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.fhir.search import normalize
from app.models.explanation_of_benefit import (
    CLAIM_TYPES,
    ENTERER_TYPES,
    FACILITY_TYPES,
    PATIENT_TYPES,
    PAYEE_TYPES,
    PROVIDER_TYPES,
    REFERENCE_TYPES,
    ExplanationOfBenefitIdentifier,
    ExplanationOfBenefitReference,
    ExplanationOfBenefitStatus,
)
from app.repository._content_index import identifier_rows, period_bounds

from ._shared import typed


def _status(code: str | None) -> ExplanationOfBenefitStatus | None:
    """The enum member for a status code; None for a missing or unknown one."""
    return next((m for m in ExplanationOfBenefitStatus if m.value == code), None)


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
    """Search columns on the explanation of benefit row itself."""
    created = document.get("created")
    start, end = (
        period_bounds({"start": created, "end": created}) if created else (None, None)
    )
    disposition = document.get("disposition")
    return {
        "status": _status(document.get("status")),
        "created_start": start,
        "created_end": end,
        "disposition": disposition,
        "disposition_norm": normalize(disposition) if disposition else None,
        **_ref_columns("patient", document.get("patient"), PATIENT_TYPES),
        **_ref_columns("claim", document.get("claim"), CLAIM_TYPES),
        **_ref_columns("enterer", document.get("enterer"), ENTERER_TYPES),
        **_ref_columns("provider", document.get("provider"), PROVIDER_TYPES),
        **_ref_columns("facility", document.get("facility"), FACILITY_TYPES),
        **_ref_columns(
            "payee", (document.get("payee") or {}).get("party"), PAYEE_TYPES
        ),
    }


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return ExplanationOfBenefitReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def _reference_rows(document: dict) -> list:
    found = [
        _reference_row("care-team", member.get("provider"))
        for member in document.get("careTeam") or []
    ]
    found += [
        _reference_row("coverage", insurance.get("coverage"))
        for insurance in document.get("insurance") or []
    ]
    found += [
        _reference_row("procedure-udi", udi)
        for procedure in document.get("procedure") or []
        for udi in procedure.get("udi") or []
    ]
    for item in document.get("item") or []:
        found += [_reference_row("encounter", e) for e in item.get("encounter") or []]
        found += [_reference_row("item-udi", u) for u in item.get("udi") or []]
        for detail in item.get("detail") or []:
            found += [_reference_row("detail-udi", u) for u in detail.get("udi") or []]
            found += [
                _reference_row("subdetail-udi", u)
                for sub in detail.get("subDetail") or []
                for u in sub.get("udi") or []
            ]
    return [row for row in found if row is not None]


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by ExplanationOfBenefitModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(ExplanationOfBenefitIdentifier, identifier)
        ],
        "references": _reference_rows(document),
    }
