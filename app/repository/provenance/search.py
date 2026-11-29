"""
FHIR R4 Provenance search parameters (https://www.hl7.org/fhir/R4/provenance.html#search) plus
the common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from provenance_search() below. Same
arrangement as app.repository.detected_issue.search (shared reference table, Reference(Any)).

Each parameter's SQL reads only the search index (ProvenanceModel's columns and child tables,
see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import (
    coded_token_match,
    date_match,
    period_match,
    reference_match,
    token_condition,
)
from app.fhir.search.values import parse_token
from app.models.provenance import (
    AGENT_TYPES,
    ENTITY_TYPES,
    LOCATION_TYPES,
    TARGET_TYPES,
    ProvenanceModel,
    ProvenanceReference,
    ProvenanceToken,
)
from app.repository._search_targets import MODELED

P = ProvenanceModel
_Tk = ProvenanceToken
_R = ProvenanceReference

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
    return exists(select(literal(1)).where(model.provenance_pk == P.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.provenance_pk == P.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(P.updated_at, P.created_at)


def _referenced(target: str, inner, ctx):
    """ids of `target` rows (same tenant) matching a chained condition. Does not correlate to
    the outer row - it ranges over the referenced resource."""
    model, id_col = _model(target)
    return select(id_col).where(model.tenant_id == ctx.tenant_id, inner).correlate(None)


# -- parameters ----------------------------------------------------------------------------


def _id_match(value, modifier, ctx):
    token = parse_token(value)
    if (
        token.system or not (token.code or "").isdigit()
    ):  # ids are the numeric public id
        return false()
    return P.provenance_id == int(token.code)


def _recorded_match(value, modifier, ctx):
    return date_match(P.recorded, value)


def _when_match(value, modifier, ctx):
    # `occurred as dateTime`: matched as the range it covers (an occurredPeriod never matches).
    return period_match(P.occurred_start, P.occurred_end, value)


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


# -- references: the shared table (target / patient, agent, entity) and `location` ----------


def _reference_param(param: str, targets: tuple[str, ...], narrowed: str | None = None):
    """(match, present, chain, sort) for the rows of `param`. `narrowed` restricts them to one
    type (`patient` is `target` resolved to a Patient)."""
    filters = [_R.param == param]
    if narrowed:
        filters.append(_R.reference_type == narrowed)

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


def _location_param():
    """(match, present, chain, sort) for `location`, held as columns."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return token_condition(
                P.location_identifier_system,
                P.location_identifier_value,
                parse_token(value),
            )
        return reference_match(
            P.location_type,
            P.location_id,
            P.location_reference,
            value,
            modifier,
            ctx,
            LOCATION_TYPES,
            str,
        )

    def present(ctx):
        return or_(
            P.location_reference.is_not(None),
            P.location_identifier_value.is_not(None),
        )

    def chain(target, inner, ctx):
        return and_(
            P.location_type == target,
            P.location_id.in_(_referenced(target, inner, ctx)),
        )

    return match, present, chain, lambda: P.location_id


# -- _include / _revinclude ----------------------------------------------------------------


async def _fetch(session, stmt) -> list:
    return list((await session.execute(stmt)).scalars().all())


async def _load(session, ctx, resource_type: str, ids) -> list:
    if not ids:
        return []
    model, id_col = _model(resource_type)
    return await _fetch(
        session, select(model).where(model.tenant_id == ctx.tenant_id, id_col.in_(ids))
    )


def _include_reference(param: str, resource_type: str):
    """_include of a reference-table parameter: the rows of `resource_type`."""

    async def fetch(session, ctx, provenances):
        ids = select(_R.reference_id).where(
            _R.provenance_pk.in_({p.id for p in provenances}),
            _R.param == param,
            _R.reference_type == resource_type,
            _R.reference_id.is_not(None),
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars().all()),
        )

    return fetch


def _include_location(resource_type: str):
    async def fetch(session, ctx, provenances):
        ids = {
            p.location_id
            for p in provenances
            if p.location_type == resource_type and p.location_id
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def revinclude_provenances_via_reference(param: str, resource_type: str, key):
    """_revinclude=Provenance:target / :agent / :entity - provenances with a row of `param`
    pointing at one of these rows (matched on the public id `key(row)`)."""

    async def fetch(session, ctx, rows):
        pks = select(_R.provenance_pk).where(
            _R.param == param,
            _R.reference_type == resource_type,
            _R.reference_id.in_({key(r) for r in rows}),
        )
        return await _fetch(
            session, select(P).where(P.tenant_id == ctx.tenant_id, P.id.in_(pks))
        )

    return fetch


def revinclude_provenances_via_location(resource_type: str, key):
    async def fetch(session, ctx, rows):
        return await _fetch(
            session,
            select(P).where(
                P.tenant_id == ctx.tenant_id,
                P.location_type == resource_type,
                P.location_id.in_({key(r) for r in rows}),
            ),
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders Provenance rows."""
    from app.fhir.mappers.provenance import to_fhir_provenance
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "Provenance",
            lambda p: p.provenance_id,
            to_fhir_provenance,
            "provenances",
        )
    )


# -- registry ------------------------------------------------------------------------------

_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}


@cache
def provenance_search() -> SearchRegistry:
    _register_kind()

    def token(name, description, expression, example):
        match, present, sort = _token_param(name)
        return SearchParam(
            name,
            "token",
            description,
            expression,
            match,
            present,
            _TOKEN,
            sort=sort,
            example=example,
        )

    def reference(name, description, expression, parts, targets, example):
        match, present, chain, sort = parts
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
            "Logical id of the resource (the public provenance id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: P.provenance_id,
            example="270000",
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
        reference(
            "agent",
            "Who participated",
            "Provenance.agent.who",
            _reference_param("agent", AGENT_TYPES),
            AGENT_TYPES,
            "Practitioner/30001",
        ),
        token(
            "agent-role",
            "What the agents role was",
            "Provenance.agent.role",
            "http://terminology.hl7.org/CodeSystem/v3-RoleClass|AGNT",
        ),
        token(
            "agent-type",
            "How the agent participated",
            "Provenance.agent.type",
            "http://terminology.hl7.org/CodeSystem/provenance-participant-type|author",
        ),
        reference(
            "entity",
            "Identity of an entity used in the activity",
            "Provenance.entity.what",
            _reference_param("entity", ENTITY_TYPES),
            ENTITY_TYPES,
            "DocumentReference/320000",
        ),
        reference(
            "location",
            "Where the activity occurred, if relevant",
            "Provenance.location",
            _location_param(),
            LOCATION_TYPES,
            "230000",
        ),
        reference(
            "patient",
            "Target Reference(s), if a Patient",
            "Provenance.target.where(resolve() is Patient)",
            _reference_param("target", ("Patient",), narrowed="Patient"),
            ("Patient",),
            "10001",
        ),
        SearchParam(
            "recorded",
            "date",
            "When the activity was recorded / updated",
            "Provenance.recorded",
            _recorded_match,
            lambda ctx: P.recorded.is_not(None),
            sort=lambda: P.recorded,
            example="ge2026-01-01",
        ),
        token(
            "signature-type",
            "Indication of the reason the entity signed the object(s)",
            "Provenance.signature.type",
            "urn:iso-astm:E1762-95:2013|1.2.840.10065.1.12.1.1",
        ),
        reference(
            "target",
            "Target Reference(s) (usually version specific)",
            "Provenance.target",
            _reference_param("target", TARGET_TYPES),
            TARGET_TYPES,
            "Patient/10001",
        ),
        SearchParam(
            "when",
            "date",
            "When the activity occurred",
            "(Provenance.occurred as dateTime)",
            _when_match,
            lambda ctx: P.occurred_start.is_not(None),
            sort=lambda: P.occurred_start,
            example="ge2026-01-01",
        ),
    ]

    def table_includes(name, param, targets):
        return tuple(
            IncludeTarget("Provenance", name, t, _include_reference(param, t))
            for t in targets
            if t in _MODELED
        )

    return SearchRegistry(
        resource_type="Provenance",
        params={p.name: p for p in params},
        # Σ elements in the R4 Provenance definition (beyond id/meta/implicitRules).
        summary_elements=frozenset({"target", "recorded", "agent", "entity"}),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"target", "recorded", "agent"}),
        includes=(
            *table_includes("patient", "target", ("Patient",)),
            *table_includes("target", "target", TARGET_TYPES),
            *table_includes("agent", "agent", AGENT_TYPES),
            *table_includes("entity", "entity", ENTITY_TYPES),
            *(
                IncludeTarget("Provenance", "location", t, _include_location(t))
                for t in LOCATION_TYPES
                if t in _MODELED
            ),
        ),
        # `Provenance:target` comes with every registry (SearchRegistry.all_revincludes); the
        # reverse of `agent`, `location` and the rest is declared by hand where it is useful.
        revincludes=(),
        default_sort=lambda: [P.provenance_id.desc()],
    )
