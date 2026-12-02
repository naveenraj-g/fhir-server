"""
FHIR R4 Basic search parameters (https://www.hl7.org/fhir/R4/basic.html#search) plus the common
`_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`, `_include` /
`_revinclude`, and the OpenAPI docs all come from basic_search() below.

Each parameter's SQL reads only the search index (BasicModel's columns and child tables, see its
docstring) - never `content`.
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
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.basic import (
    AUTHOR_TYPES,
    SUBJECT_TYPES,
    BasicCode,
    BasicIdentifier,
    BasicModel,
)
from app.repository._search_targets import MODELED

B = BasicModel
_I = BasicIdentifier
_C = BasicCode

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
    return exists(select(literal(1)).where(model.basic_pk == B.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.basic_pk == B.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(B.updated_at, B.created_at)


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
    return B.basic_id == int(token.code)


def _created_match(value, modifier, ctx):
    return period_match(B.created_start, B.created_end, value)


# -- tokens in child tables ----------------------------------------------------------------


def _identifier_match(value, modifier, ctx):
    if modifier == "text":
        return _exists(
            _I, token_text_match((_I.type_text_norm, _I.type_display_norm), value)
        )
    if modifier == "of-type":
        wanted_system, wanted_code, wanted = parse_of_type(value)
        return _exists(
            _I,
            _I.type_system == wanted_system,
            _I.type_code == wanted_code,
            _I.value == wanted,
        )
    return _exists(_I, token_match(_I.system, _I.value, value))


def _code_match(value, modifier, ctx):
    return _exists(
        _C,
        coded_token_match(
            _C.system, _C.code, value, modifier, (_C.text_norm, _C.display_norm)
        ),
    )


# -- references ----------------------------------------------------------------------------


def _column_ref(prefix: str, targets: tuple[str, ...], narrowed: str | None = None):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the basic
    row. `narrowed` restricts it to one type (`patient` is `subject` resolved to a Patient)."""
    ref, type_, id_ = (
        getattr(B, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(B, f"{prefix}_identifier_system"),
        getattr(B, f"{prefix}_identifier_value"),
    )
    # `is_not(None)` keeps `NOT present` (`:missing=true`) from going NULL for a row whose
    # reference has no resolved type (a logical, identifier-only reference).
    type_filter = (type_.is_not(None), type_ == narrowed) if narrowed else ()

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return and_(
                token_condition(ident_system, ident_value, parse_token(value)),
                *type_filter,
            )
        return reference_match(type_, id_, ref, value, modifier, ctx, targets, str)

    def present(ctx):
        return and_(or_(ref.is_not(None), ident_value.is_not(None)), *type_filter)

    def chain(target, inner, ctx):
        return and_(type_ == target, id_.in_(_referenced(target, inner, ctx)))

    return match, present, chain, lambda: id_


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


def _include_column(prefix: str, resource_type: str):
    async def fetch(session, ctx, basics):
        type_, id_ = f"{prefix}_type", f"{prefix}_id"
        ids = {
            getattr(x, id_)
            for x in basics
            if getattr(x, type_) == resource_type and getattr(x, id_)
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def revinclude_basics_via_column(prefix: str, resource_type: str, key):
    """_revinclude=Basic:subject / :patient / :author."""

    async def fetch(session, ctx, rows):
        type_, id_ = getattr(B, f"{prefix}_type"), getattr(B, f"{prefix}_id")
        return await _fetch(
            session,
            select(B).where(
                B.tenant_id == ctx.tenant_id,
                type_ == resource_type,
                id_.in_({key(r) for r in rows}),
            ),
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders Basic rows."""
    from app.fhir.mappers.basic import to_fhir_basic
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(ResourceKind("Basic", lambda x: x.basic_id, to_fhir_basic, "basics"))


# -- registry ------------------------------------------------------------------------------

_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_IDENTIFIER = frozenset({"text", "not", "of-type", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
_IDENTIFIER_TEXT_DOC = {
    "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
}


@cache
def basic_search() -> SearchRegistry:
    _register_kind()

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
            "Logical id of the resource (the public basic id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: B.basic_id,
            example="960000",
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
            "author",
            "Who created",
            "Basic.author",
            _column_ref("author", AUTHOR_TYPES),
            AUTHOR_TYPES,
            "Practitioner/30001",
        ),
        SearchParam(
            "code",
            "token",
            "Kind of Resource",
            "Basic.code",
            _code_match,
            lambda ctx: _exists(_C),
            _TOKEN,
            sort=lambda: _child_sort(_C.code, _C),
            example="http://terminology.hl7.org/CodeSystem/basic-resource-type|referral",
        ),
        SearchParam(
            "created",
            "date",
            "When created",
            "Basic.created",
            _created_match,
            lambda ctx: B.created_start.is_not(None),
            sort=lambda: B.created_start,
            example="ge2026-01-01",
        ),
        SearchParam(
            "identifier",
            "token",
            "Business identifier",
            "Basic.identifier",
            _identifier_match,
            lambda ctx: _exists(_I, or_(_I.value.is_not(None), _I.system.is_not(None))),
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/basic|BASIC-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        reference(
            "patient",
            "Identifies the focus of this resource",
            "Basic.subject.where(resolve() is Patient)",
            _column_ref("subject", ("Patient",), narrowed="Patient"),
            ("Patient",),
            "10001",
        ),
        reference(
            "subject",
            "Identifies the focus of this resource",
            "Basic.subject",
            _column_ref("subject", SUBJECT_TYPES),
            SUBJECT_TYPES,
            "Patient/10001",
        ),
    ]

    return SearchRegistry(
        resource_type="Basic",
        params={p.name: p for p in params},
        # Σ elements in the R4 Basic definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "code", "subject", "created", "author"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"code"}),
        includes=(
            *(
                IncludeTarget(
                    "Basic", "patient", "Patient", _include_column("subject", "Patient")
                ),
            ),
            *(
                IncludeTarget("Basic", "subject", t, _include_column("subject", t))
                for t in SUBJECT_TYPES
                if t in _MODELED
            ),
            *(
                IncludeTarget("Basic", "author", t, _include_column("author", t))
                for t in AUTHOR_TYPES
                if t in _MODELED
            ),
        ),
        # Nothing points at a Basic through an R4 search parameter.
        revincludes=(),
        default_sort=lambda: [B.basic_id.desc()],
    )
