"""
FHIR R4 Linkage search parameters (https://www.hl7.org/fhir/R4/linkage.html#search) plus the
common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from linkage_search() below.

Each parameter's SQL reads only the search index (LinkageModel's columns and child table, see
its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import date_match, reference_match, token_condition
from app.fhir.search.values import parse_token
from app.models.linkage import (
    AUTHOR_TYPES,
    ITEM_TYPES,
    LinkageItem,
    LinkageModel,
)
from app.repository._search_targets import MODELED

L = LinkageModel
_I = LinkageItem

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


def _exists(*conditions):
    """Correlated EXISTS against the item rows."""
    return exists(select(literal(1)).where(_I.linkage_pk == L.id, *conditions))


def _child_sort(*conditions):
    """_sort key for a parameter held in the item rows (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(_I.reference_id))
            .where(_I.linkage_pk == L.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(L.updated_at, L.created_at)


def _referenced(target: str, inner, ctx):
    """ids of `target` rows (same tenant) matching a chained condition. Does not correlate to
    the outer row - it ranges over the referenced resource."""
    model, id_col = _model(target)
    return select(id_col).where(model.tenant_id == ctx.tenant_id, inner).correlate(None)


def _id_match(value, modifier, ctx):
    token = parse_token(value)
    if (
        token.system or not (token.code or "").isdigit()
    ):  # ids are the numeric public id
        return false()
    return L.linkage_id == int(token.code)


# -- references ----------------------------------------------------------------------------


def _item_reference(*filters):
    """(match, present, chain, sort) for the `resource` Reference(Any) of the item rows selected
    by `filters` (`item`: all of them, `source`: the ones whose type is `source`)."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return _exists(
                *filters,
                token_condition(
                    _I.reference_identifier_system,
                    _I.reference_identifier_value,
                    parse_token(value),
                ),
            )
        return _exists(
            *filters,
            reference_match(
                _I.reference_type,
                _I.reference_id,
                _I.reference_reference,
                value,
                modifier,
                ctx,
                ITEM_TYPES,
                str,
            ),
        )

    def present(ctx):
        return _exists(
            *filters,
            or_(
                _I.reference_reference.is_not(None),
                _I.reference_identifier_value.is_not(None),
            ),
        )

    def chain(target, inner, ctx):
        return _exists(
            *filters,
            _I.reference_type == target,
            _I.reference_id.in_(_referenced(target, inner, ctx)),
        )

    return match, present, chain, lambda: _child_sort(*filters)


def _author_ref():
    """(match, present, chain, sort) for `author`, held as `author_*` columns on the row."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return token_condition(
                L.author_identifier_system,
                L.author_identifier_value,
                parse_token(value),
            )
        return reference_match(
            L.author_type,
            L.author_id,
            L.author_reference,
            value,
            modifier,
            ctx,
            AUTHOR_TYPES,
            str,
        )

    def present(ctx):
        return or_(
            L.author_reference.is_not(None), L.author_identifier_value.is_not(None)
        )

    def chain(target, inner, ctx):
        return and_(
            L.author_type == target, L.author_id.in_(_referenced(target, inner, ctx))
        )

    return match, present, chain, lambda: L.author_id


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


def _include_author(resource_type: str):
    async def fetch(session, ctx, linkages):
        ids = {
            x.author_id
            for x in linkages
            if x.author_type == resource_type and x.author_id
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def _include_item(resource_type: str, *filters):
    async def fetch(session, ctx, linkages):
        ids = select(_I.reference_id).where(
            _I.linkage_pk.in_({x.id for x in linkages}),
            _I.reference_type == resource_type,
            _I.reference_id.is_not(None),
            *filters,
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars().all()),
        )

    return fetch


def revinclude_linkages_via_author(resource_type: str, key):
    """_revinclude=Linkage:author."""

    async def fetch(session, ctx, rows):
        return await _fetch(
            session,
            select(L).where(
                L.tenant_id == ctx.tenant_id,
                L.author_type == resource_type,
                L.author_id.in_({key(r) for r in rows}),
            ),
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders Linkage rows."""
    from app.fhir.mappers.linkage import to_fhir_linkage
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "Linkage",
            lambda x: x.linkage_id,
            to_fhir_linkage,
            "linkages",
        )
    )


# -- registry ------------------------------------------------------------------------------

_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
_SOURCE = _I.item_type == "source"


@cache
def linkage_search() -> SearchRegistry:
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
            "Logical id of the resource (the public linkage id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: L.linkage_id,
            example="950000",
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
            "Author of the Linkage",
            "Linkage.author",
            _author_ref(),
            AUTHOR_TYPES,
            "Practitioner/30001",
        ),
        reference(
            "item",
            "Matches on any item in the Linkage",
            "Linkage.item.resource",
            _item_reference(),
            ITEM_TYPES,
            "Patient/10001",
        ),
        reference(
            "source",
            "Matches on any item in the Linkage with a type of 'source'",
            "Linkage.item.resource",
            _item_reference(_SOURCE),
            ITEM_TYPES,
            "Patient/10001",
        ),
    ]

    return SearchRegistry(
        resource_type="Linkage",
        params={p.name: p for p in params},
        # Σ elements in the R4 Linkage definition (beyond id/meta/implicitRules).
        summary_elements=frozenset({"active", "author", "item"}),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"item"}),
        includes=(
            *(
                IncludeTarget("Linkage", "author", t, _include_author(t))
                for t in AUTHOR_TYPES
                if t in _MODELED
            ),
            *(
                IncludeTarget("Linkage", "item", t, _include_item(t))
                for t in ITEM_TYPES
                if t in _MODELED
            ),
            *(
                IncludeTarget("Linkage", "source", t, _include_item(t, _SOURCE))
                for t in ITEM_TYPES
                if t in _MODELED
            ),
        ),
        # Nothing points at a Linkage through an R4 search parameter.
        revincludes=(),
        default_sort=lambda: [L.linkage_id.desc()],
    )
