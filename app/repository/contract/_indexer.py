"""
FHIR Contract document -> search index. The only write-side mapper.

Contract's whole resource is stored verbatim in ContractModel.content; this module derives
every *other* column and child row from it - exactly the values the FHIR R4 Contract search
parameters filter on (https://www.hl7.org/fhir/R4/contract.html#search), nothing more. See
ContractModel's docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.models.contract import (
    REFERENCE_TYPES,
    ContractIdentifier,
    ContractReference,
    ContractStatus,
)
from app.repository._content_index import identifier_rows, period_bounds

from ._shared import typed


def _member(enum, code: str | None):
    """The enum member for a code; None for an unknown one, which the column cannot hold (the
    native validator lets an unknown `status` through, so it is stored and not indexed)."""
    return next((m for m in enum if m.value == code), None)


def index_columns(document: dict) -> dict:
    """Search columns on the contract row itself."""
    issued = document.get("issued")
    start, end = (
        period_bounds({"start": issued, "end": issued}) if issued else (None, None)
    )
    return {
        "status": _member(ContractStatus, document.get("status")),
        "issued_start": start,
        "issued_end": end,
        "url": document.get("url"),
        "instantiates_uri": document.get("instantiatesUri"),
    }


def _identifier_rows(document: dict) -> list:
    rows = []
    for identifier in document.get("identifier") or []:
        rows += identifier_rows(ContractIdentifier, identifier)
    return rows


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return ContractReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def _reference_rows(document: dict) -> list:
    found = [_reference_row("subject", r) for r in document.get("subject") or []]
    found += [_reference_row("authority", r) for r in document.get("authority") or []]
    found += [_reference_row("domain", r) for r in document.get("domain") or []]
    found += [
        _reference_row("signer", s.get("party")) for s in document.get("signer") or []
    ]
    return [row for row in found if row is not None]


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by ContractModel relationship name."""
    return {
        "identifiers": _identifier_rows(document),
        "references": _reference_rows(document),
    }
