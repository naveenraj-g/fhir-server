"""
FHIR R4 AuditEvent search parameters (https://www.hl7.org/fhir/R4/auditevent.html#search) plus
the common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from audit_event_search() below. Same
arrangement as app.repository.provenance.search (shared child tables told apart by `param`,
Reference(Any)).

Each parameter's SQL reads only the search index (AuditEventModel's columns and child tables,
see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import exists, false, func, literal, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import (
    coded_token_match,
    date_match,
    reference_match,
    string_match,
    token_condition,
    uri_match,
)
from app.fhir.search.values import parse_token
from app.models.audit_event import (
    AGENT_TYPES,
    ENTITY_TYPES,
    SOURCE_TYPES,
    AuditEventAction,
    AuditEventModel,
    AuditEventOutcome,
    AuditEventPolicy,
    AuditEventReference,
    AuditEventString,
    AuditEventToken,
)
from app.repository._search_targets import MODELED

A = AuditEventModel
_Tk = AuditEventToken
_S = AuditEventString
_R = AuditEventReference
_P = AuditEventPolicy
_ACTION_SYSTEM = "http://hl7.org/fhir/audit-event-action"
_OUTCOME_SYSTEM = "http://hl7.org/fhir/audit-event-outcome"
# `patient` reads agent.who and entity.what.
_PATIENT_PARAMS = ("agent", "entity")

# Every rebuilt resource type this server can chain through and `_include`: derived from
# RESOURCE_REGISTRY by app/repository/_search_targets.py, so there is no list to keep here.
#   type -> (model module, model class, public id column, search module, search factory)
_MODELED = MODELED


def _model(resource_type: str):
    module, cls, id_col, *_ = _MODELED[resource_type]
    model = getattr(importlib.import_module(module), cls)
    return model, getattr(model, id_col)


def _registry_of(resource_type: str):
    def get():
        _m, _c, _i, module, factory = _MODELED[resource_type]
        return getattr(importlib.import_module(module), factory)()

    return get


def _exists(model, *conditions):
    """Correlated EXISTS against one of the index child tables."""
    return exists(select(literal(1)).where(model.audit_event_pk == A.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.audit_event_pk == A.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(A.updated_at, A.created_at)


def _referenced(target: str, inner, ctx):
    """ids of `target` rows (same tenant) matching a chained condition. Does not correlate to
    the outer row - it ranges over the referenced resource."""
    model, id_col = _model(target)
    return select(id_col).where(model.tenant_id == ctx.tenant_id, inner).correlate(None)


# -- plain values --------------------------------------------------------------------------


def _id_match(value, modifier, ctx):
    token = parse_token(value)
    if (
        token.system or not (token.code or "").isdigit()
    ):  # ids are the numeric public id
        return false()
    return A.audit_event_id == int(token.code)


def _enum_match(column, enum, system: str):
    """A `code` with a required binding: `code` or `system|code`; another system or `|code` (no
    system) never matches; an unknown code matches nothing (rather than failing the Postgres
    enum cast)."""

    def match(value, modifier, ctx):
        token = parse_token(value)
        if token.system is not None and token.system != system:
            return false()
        if token.code is None:
            return column.is_not(None)
        try:
            return column == enum(token.code)
        except ValueError:
            return false()

    return match


def _date_match(value, modifier, ctx):
    return date_match(A.recorded, value)


def _policy_match(value, modifier, ctx):
    return _exists(_P, uri_match(_P.uri, value, modifier))


# -- tokens and strings in child tables ----------------------------------------------------


def _token_param(param: str):
    """(match, present, sort) for one of the token parameters held in the shared token table,
    selected by its `param` value."""

    def match(value, modifier, ctx):
        return _exists(
            _Tk,
            _Tk.param == param,
            coded_token_match(
                _Tk.system, _Tk.code, value, modifier, (_Tk.text_norm, _Tk.display_norm)
            ),
        )

    def present(ctx):
        return _exists(_Tk, _Tk.param == param)

    def sort():
        return _child_sort(_Tk.code, _Tk, _Tk.param == param)

    return match, present, sort


def _string_param(param: str):
    """(match, present, sort) for one of the string parameters held in the shared string
    table."""

    def match(value, modifier, ctx):
        return _exists(
            _S,
            _S.param == param,
            string_match(_S.value, _S.value_norm, value, modifier),
        )

    def present(ctx):
        return _exists(_S, _S.param == param)

    def sort():
        return _child_sort(_S.value_norm, _S, _S.param == param)

    return match, present, sort


# -- references ----------------------------------------------------------------------------


def _reference(targets: tuple[str, ...], *filters):
    """(match, present, chain, sort) for the Reference rows selected by `filters`."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return _exists(
                _R,
                *filters,
                token_condition(
                    _R.reference_identifier_system,
                    _R.reference_identifier_value,
                    parse_token(value),
                ),
            )
        return _exists(
            _R,
            *filters,
            reference_match(
                _R.reference_type,
                _R.reference_id,
                _R.reference_reference,
                value,
                modifier,
                ctx,
                targets,
                str,
            ),
        )

    def present(ctx):
        return _exists(
            _R,
            *filters,
            or_(
                _R.reference_reference.is_not(None),
                _R.reference_identifier_value.is_not(None),
            ),
        )

    def chain(target, inner, ctx):
        return _exists(
            _R,
            *filters,
            _R.reference_type == target,
            _R.reference_id.in_(_referenced(target, inner, ctx)),
        )

    def sort():
        return _child_sort(_R.reference_id, _R, *filters)

    return match, present, chain, sort


def _patient_filters():
    return (_R.param.in_(_PATIENT_PARAMS), _R.reference_type == "Patient")


def _filters_of(param: str):
    """The Reference rows a reference search parameter reads."""
    return _patient_filters() if param == "patient" else (_R.param == param,)


# -- _include / _revinclude ----------------------------------------------------------------


async def _fetch(session, stmt) -> list:
    return list((await session.execute(stmt)).scalars().all())


def _include(param: str, resource_type: str):
    async def fetch(session, ctx, events):
        ids = select(_R.reference_id).where(
            _R.audit_event_pk.in_({e.id for e in events}),
            _R.reference_type == resource_type,
            _R.reference_id.is_not(None),
            *_filters_of(param),
        )
        wanted = set((await session.execute(ids)).scalars().all())
        if not wanted:
            return []
        model, id_col = _model(resource_type)
        return await _fetch(
            session,
            select(model).where(model.tenant_id == ctx.tenant_id, id_col.in_(wanted)),
        )

    return fetch


def revinclude_audit_events(param: str, resource_type: str, key):
    """_revinclude=AuditEvent:agent / :source / :patient."""

    async def fetch(session, ctx, rows):
        pks = select(_R.audit_event_pk).where(
            _R.reference_type == resource_type,
            _R.reference_id.in_({key(r) for r in rows}),
            *_filters_of(param),
        )
        return await _fetch(
            session, select(A).where(A.tenant_id == ctx.tenant_id, A.id.in_(pks))
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders AuditEvent rows."""
    from app.fhir.mappers.audit_event import to_fhir_audit_event
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "AuditEvent",
            lambda e: e.audit_event_id,
            to_fhir_audit_event,
            "audit-events",
        )
    )


# -- registry ------------------------------------------------------------------------------

_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_PLAIN_TOKEN = frozenset({"not", "missing"})
_STRING = frozenset({"exact", "contains", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}


@cache
def audit_event_search() -> SearchRegistry:
    _register_kind()

    def token(name, description, expression, example, modifiers=_TOKEN):
        match, present, sort = _token_param(name)
        return SearchParam(
            name,
            "token",
            description,
            expression,
            match,
            present,
            modifiers,
            sort=sort,
            example=example,
        )

    def string(name, description, expression, example):
        match, present, sort = _string_param(name)
        return SearchParam(
            name,
            "string",
            description,
            expression,
            match,
            present,
            _STRING,
            sort=sort,
            example=example,
        )

    def reference(name, description, expression, targets, example):
        match, present, chain, sort = _reference(targets, *_filters_of(name))
        return SearchParam(
            name,
            "reference",
            description,
            expression,
            match,
            present,
            _REFERENCE,
            targets=targets,
            chain=chain,
            chain_targets={t: _registry_of(t) for t in targets if t in _MODELED},
            sort=sort,
            example=example,
            modifier_docs=_IDENTIFIER_DOC,
        )

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public audit event id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: A.audit_event_id,
            example="340000",
        ),
        SearchParam(
            "_lastUpdated",
            "date",
            "When the resource last changed (meta.lastUpdated)",
            "Resource.meta.lastUpdated",
            lambda v, m, ctx: date_match(last_updated(), v),
            lambda ctx: true(),
            sort=last_updated,
            example="ge2024-01-01",
        ),
        SearchParam(
            "action",
            "token",
            f"C | R | U | D | E (system {_ACTION_SYSTEM})",
            "AuditEvent.action",
            _enum_match(A.action, AuditEventAction, _ACTION_SYSTEM),
            lambda ctx: A.action.is_not(None),
            _PLAIN_TOKEN,
            sort=lambda: A.action,
            example="R",
        ),
        string(
            "address",
            "Identifier for the network access point of the user device",
            "AuditEvent.agent.network.address",
            "192.0.2.10",
        ),
        reference(
            "agent",
            "Identifier of who",
            "AuditEvent.agent.who",
            AGENT_TYPES,
            "Practitioner/30001",
        ),
        string(
            "agent-name",
            "Human friendly name for the agent",
            "AuditEvent.agent.name",
            "Grahame",
        ),
        token(
            "agent-role",
            "Agent role in the event",
            "AuditEvent.agent.role",
            "http://terminology.hl7.org/CodeSystem/v3-RoleClass|PROV",
        ),
        token(
            "altid",
            "Alternative User identity (a plain string: the value only)",
            "AuditEvent.agent.altId",
            "601847123",
            _PLAIN_TOKEN,
        ),
        SearchParam(
            "date",
            "date",
            "Time when the event was recorded",
            "AuditEvent.recorded",
            _date_match,
            lambda ctx: A.recorded.is_not(None),
            sort=lambda: A.recorded,
            example="ge2026-01-01",
        ),
        reference(
            "entity",
            "Specific instance of resource",
            "AuditEvent.entity.what",
            ENTITY_TYPES,
            "Observation/160001",
        ),
        string(
            "entity-name",
            "Descriptor for entity",
            "AuditEvent.entity.name",
            "Example",
        ),
        token(
            "entity-role",
            "What role the entity played",
            "AuditEvent.entity.role",
            "http://terminology.hl7.org/CodeSystem/object-role|1",
        ),
        token(
            "entity-type",
            "Type of entity involved",
            "AuditEvent.entity.type",
            "http://terminology.hl7.org/CodeSystem/audit-entity-type|1",
        ),
        SearchParam(
            "outcome",
            "token",
            f"0 | 4 | 8 | 12 (system {_OUTCOME_SYSTEM})",
            "AuditEvent.outcome",
            _enum_match(A.outcome, AuditEventOutcome, _OUTCOME_SYSTEM),
            lambda ctx: A.outcome.is_not(None),
            _PLAIN_TOKEN,
            sort=lambda: A.outcome,
            example="0",
        ),
        reference(
            "patient",
            "Identifier of who, or the specific instance of resource, when it is a Patient",
            "AuditEvent.agent.who.where(resolve() is Patient) | "
            "AuditEvent.entity.what.where(resolve() is Patient)",
            ("Patient",),
            "10001",
        ),
        SearchParam(
            "policy",
            "uri",
            "Policy that authorized event",
            "AuditEvent.agent.policy",
            _policy_match,
            lambda ctx: _exists(_P),
            frozenset({"below", "above", "missing"}),
            sort=lambda: _child_sort(_P.uri, _P),
            example="https://fhir-server.dev/fhir/policy/access",
        ),
        token(
            "site",
            "Logical source location within the enterprise (a plain string: the value only)",
            "AuditEvent.source.site",
            "Cloud",
            _PLAIN_TOKEN,
        ),
        reference(
            "source",
            "The identity of source detecting the event",
            "AuditEvent.source.observer",
            SOURCE_TYPES,
            "Device/630001",
        ),
        token(
            "subtype",
            "More specific type/id for the event",
            "AuditEvent.subtype",
            "http://hl7.org/fhir/restful-interaction|read",
        ),
        token(
            "type",
            "Type/identifier of event",
            "AuditEvent.type",
            "http://terminology.hl7.org/CodeSystem/audit-event-type|rest",
        ),
    ]

    def includes(name, targets):
        return tuple(
            IncludeTarget("AuditEvent", name, t, _include(name, t))
            for t in targets
            if t in _MODELED
        )

    return SearchRegistry(
        resource_type="AuditEvent",
        params={p.name: p for p in params},
        # Σ elements in the R4 AuditEvent definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"type", "subtype", "action", "period", "recorded", "outcome"}
            | {"outcomeDesc", "purposeOfEvent"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"type", "recorded", "agent", "source"}),
        includes=(
            *includes("patient", ("Patient",)),
            *includes("agent", AGENT_TYPES),
            *includes("source", SOURCE_TYPES),
            *includes("entity", ENTITY_TYPES),
        ),
        # Nothing but `Provenance:target` (added to every registry) points back here.
        revincludes=(),
        default_sort=lambda: [A.audit_event_id.desc()],
    )
