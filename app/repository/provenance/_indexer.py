"""
FHIR Provenance document -> search index. The only write-side mapper.

Provenance's whole resource is stored verbatim in ProvenanceModel.content; this module derives
every *other* column and child row from it - exactly the values the FHIR R4 Provenance search
parameters filter on (https://www.hl7.org/fhir/R4/provenance.html#search), nothing more. See
ProvenanceModel's docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.provenance import (
    LOCATION_TYPES,
    REFERENCE_TYPES,
    ProvenanceReference,
    ProvenanceToken,
)
from app.repository._content_index import period_bounds, reference_columns, type_rows

from ._shared import typed


def _range(value: str | None):
    """(start, end) of the half-open range a dateTime / instant covers at its written
    precision; (None, None) when absent."""
    return period_bounds({"start": value, "end": value}) if value else (None, None)


def index_columns(document: dict) -> dict:
    """Search columns on the provenance row itself."""
    occurred_start, occurred_end = _range(document.get("occurredDateTime"))
    return {
        "recorded": _range(document.get("recorded"))[0],
        "occurred_start": occurred_start,
        "occurred_end": occurred_end,
        **reference_columns("location", document.get("location"), LOCATION_TYPES[0]),
    }


def _concept(param: str, concept: dict | None) -> list:
    return type_rows(partial(ProvenanceToken, param=param), concept) if concept else []


def _token_rows(document: dict) -> list:
    rows = []
    for agent in document.get("agent") or []:
        rows += _concept("agent-type", agent.get("type"))
        for role in agent.get("role") or []:
            rows += _concept("agent-role", role)
    for signature in document.get("signature") or []:
        # `type` is a list of bare Codings: indexed like the codings of one concept
        rows += _concept("signature-type", {"coding": signature.get("type") or []})
    return rows


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return ProvenanceReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def _reference_rows(document: dict) -> list:
    found = [_reference_row("target", t) for t in document.get("target") or []]
    found += [
        _reference_row("agent", a.get("who")) for a in document.get("agent") or []
    ]
    found += [
        _reference_row("entity", e.get("what")) for e in document.get("entity") or []
    ]
    return [row for row in found if row is not None]


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by ProvenanceModel relationship name."""
    return {
        "tokens": _token_rows(document),
        "references": _reference_rows(document),
    }
