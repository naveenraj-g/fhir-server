"""
FHIR AuditEvent document -> search index. The only write-side mapper.

AuditEvent's whole resource is stored verbatim in AuditEventModel.content; this module derives
every *other* column and child row from it - exactly the values the FHIR R4 AuditEvent search
parameters filter on (https://www.hl7.org/fhir/R4/auditevent.html#search), nothing more. See
AuditEventModel's docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored). An AuditEvent is
only ever created, so there is no re-indexing path.
"""

from __future__ import annotations

from functools import partial

from app.fhir.search import normalize
from app.models.audit_event import (
    REFERENCE_TYPES,
    AuditEventAction,
    AuditEventOutcome,
    AuditEventPolicy,
    AuditEventReference,
    AuditEventString,
    AuditEventToken,
)
from app.repository._content_index import period_bounds, type_rows

from ._shared import typed


def _member(enum, code: str | None):
    """The enum member for a code; None for an unknown one (only possible when validation is
    switched off), which the column cannot hold."""
    return next((m for m in enum if m.value == code), None)


def index_columns(document: dict) -> dict:
    """Search columns on the audit_event row itself."""
    recorded = document.get("recorded")
    return {
        "action": _member(AuditEventAction, document.get("action")),
        "outcome": _member(AuditEventOutcome, document.get("outcome")),
        # the instant itself (the start of the range its written precision covers)
        "recorded": period_bounds({"start": recorded, "end": recorded})[0]
        if recorded
        else None,
    }


def _concept(param: str, concept: dict | None) -> list:
    return type_rows(partial(AuditEventToken, param=param), concept) if concept else []


def _coding(param: str, coding: dict | None) -> list:
    """A bare Coding, indexed like the one coding of a concept."""
    return _concept(param, {"coding": [coding]}) if coding else []


def _code(param: str, value: str | None) -> list:
    """A plain string searched as a token: the code only, no system."""
    return [AuditEventToken(param=param, code=value)] if value else []


def _token_rows(document: dict) -> list:
    rows = _coding("type", document.get("type"))
    for subtype in document.get("subtype") or []:
        rows += _coding("subtype", subtype)
    for agent in document.get("agent") or []:
        for role in agent.get("role") or []:
            rows += _concept("agent-role", role)
        rows += _code("altid", agent.get("altId"))
    rows += _code("site", (document.get("source") or {}).get("site"))
    for entity in document.get("entity") or []:
        rows += _coding("entity-type", entity.get("type"))
        rows += _coding("entity-role", entity.get("role"))
    return rows


def _string_rows(document: dict) -> list:
    found = []
    for agent in document.get("agent") or []:
        found.append(("agent-name", agent.get("name")))
        found.append(("address", (agent.get("network") or {}).get("address")))
    found += [("entity-name", e.get("name")) for e in document.get("entity") or []]
    return [
        AuditEventString(param=param, value=value, value_norm=normalize(value))
        for param, value in found
        if value
    ]


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return AuditEventReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def _reference_rows(document: dict) -> list:
    found = [_reference_row("agent", a.get("who")) for a in document.get("agent") or []]
    found.append(
        _reference_row("source", (document.get("source") or {}).get("observer"))
    )
    found += [
        _reference_row("entity", e.get("what")) for e in document.get("entity") or []
    ]
    return [row for row in found if row is not None]


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by AuditEventModel relationship name."""
    return {
        "tokens": _token_rows(document),
        "strings": _string_rows(document),
        "references": _reference_rows(document),
        "policies": [
            AuditEventPolicy(uri=uri)
            for agent in document.get("agent") or []
            for uri in agent.get("policy") or []
            if uri
        ],
    }
