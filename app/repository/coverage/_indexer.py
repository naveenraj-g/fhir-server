"""
FHIR Coverage document -> search index. The only write-side mapper.

Coverage's whole resource is stored verbatim in CoverageModel.content; this module derives every
*other* column and child row from it - exactly the values the FHIR R4 Coverage search parameters
filter on (https://www.hl7.org/fhir/R4/coverage.html#search), nothing more. See CoverageModel's
docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.fhir.search import normalize
from app.models.coverage import (
    BENEFICIARY_TYPES,
    PAYOR_TYPES,
    POLICY_HOLDER_TYPES,
    SUBSCRIBER_TYPES,
    CoverageClassValue,
    CoverageIdentifier,
    CoveragePayor,
    CoverageStatus,
    CoverageToken,
)
from app.repository._content_index import identifier_rows, type_rows

from ._shared import typed


def _status(code: str | None) -> CoverageStatus | None:
    """The enum member; None for an unknown code, which the column cannot hold. The native
    validator lets an unknown status through (HL7's JSON schema lists no codes for it), so such
    a value is stored in `content` and not indexed."""
    return next((s for s in CoverageStatus if s.value == code), None)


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
    """Search columns on the coverage row itself."""
    dependent = document.get("dependent")
    return {
        "status": _status(document.get("status")),
        "dependent": dependent,
        "dependent_norm": normalize(dependent),
        **_ref_columns("beneficiary", document.get("beneficiary"), BENEFICIARY_TYPES),
        **_ref_columns("subscriber", document.get("subscriber"), SUBSCRIBER_TYPES),
        **_ref_columns(
            "policy_holder", document.get("policyHolder"), POLICY_HOLDER_TYPES
        ),
    }


def _concept(param: str, concept: dict | None) -> list:
    return type_rows(partial(CoverageToken, param=param), concept) if concept else []


def _token_rows(document: dict) -> list:
    rows = _concept("type", document.get("type"))
    for entry in document.get("class") or []:
        rows += _concept("class-type", entry.get("type"))
    return rows


def _payor_rows(document: dict) -> list:
    rows = []
    for ref in document.get("payor") or []:
        reference = ref.get("reference")
        identifier = ref.get("identifier") or {}
        if not (reference or identifier.get("value")):
            continue
        parsed = typed(reference, PAYOR_TYPES)
        rows.append(
            CoveragePayor(
                reference_reference=reference,
                reference_type=parsed[0] if parsed else None,
                reference_id=parsed[1] if parsed else None,
                reference_identifier_system=identifier.get("system"),
                reference_identifier_value=identifier.get("value"),
            )
        )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by CoverageModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(CoverageIdentifier, identifier)
        ],
        "tokens": _token_rows(document),
        "payors": _payor_rows(document),
        "class_values": [
            CoverageClassValue(
                value=entry["value"], value_norm=normalize(entry["value"])
            )
            for entry in document.get("class") or []
            if entry.get("value")
        ],
    }
