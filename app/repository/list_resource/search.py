"""
FHIR R4 List search parameters (https://www.hl7.org/fhir/R4/list.html#search) plus the common
`_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`, `_include` /
`_revinclude`, and the OpenAPI docs all come from list_resource_search() below. Same arrangement
as app.repository.composition.search.

Each parameter's SQL reads only the search index (ListModel's columns and child tables, see its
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
    string_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.list_resource import (
    ENCOUNTER_TYPES,
    ITEM_TYPES,
    SOURCE_TYPES,
    SUBJECT_TYPES,
    ListIdentifier,
    ListItem,
    ListModel,
    ListNote,
    ListStatus,
    ListToken,
)
from app.repository._list_revinclude import item_list_revincludes
from app.repository._search_targets import MODELED

M = ListModel
_I = ListIdentifier
_Tk = ListToken
_It = ListItem
_N = ListNote
_STATUS_SYSTEM = "http://hl7.org/fhir/list-status"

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
    return exists(select(literal(1)).where(model.list_pk == M.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.list_pk == M.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(M.updated_at, M.created_at)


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
    return M.list_resource_id == int(token.code)


def _status_match(value, modifier, ctx):
    """A `code` with a required binding: `code` or `system|code`; another system or `|code` (no
    system) never matches; an unknown code matches nothing (rather than failing the Postgres
    enum cast)."""
    token = parse_token(value)
    if token.system is not None and token.system != _STATUS_SYSTEM:
        return false()
    if token.code is None:
        return M.status.is_not(None)
    try:
        return M.status == ListStatus(token.code)
    except ValueError:
        return false()


def _date_match(value, modifier, ctx):
    return period_match(M.date_start, M.date_end, value)


def _title_match(value, modifier, ctx):
    return string_match(M.title, M.title_norm, value, modifier)


def _notes_match(value, modifier, ctx):
    return _exists(_N, string_match(_N.text, _N.text_norm, value, modifier))


# -- tokens in child tables ----------------------------------------------------------------


def _identifier_match(value, modifier, ctx):
    if modifier == "text":
        return _exists(
            _I, token_text_match((_I.type_text_norm, _I.type_display_norm), value)
        )
    if modifier == "of-type":
        system, code, wanted = parse_of_type(value)
        return _exists(
            _I, _I.type_system == system, _I.type_code == code, _I.value == wanted
        )
    return _exists(_I, token_match(_I.system, _I.value, value))


def _identifier_present(ctx):
    return _exists(_I, or_(_I.value.is_not(None), _I.system.is_not(None)))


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


# -- references ----------------------------------------------------------------------------


def _item_reference():
    """(match, present, chain, sort) for `item`, held in ListItem rows."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return _exists(
                _It,
                token_condition(
                    _It.reference_identifier_system,
                    _It.reference_identifier_value,
                    parse_token(value),
                ),
            )
        return _exists(
            _It,
            reference_match(
                _It.reference_type,
                _It.reference_id,
                _It.reference_reference,
                value,
                modifier,
                ctx,
                ITEM_TYPES,
                str,
            ),
        )

    def present(ctx):
        return _exists(
            _It,
            or_(
                _It.reference_reference.is_not(None),
                _It.reference_identifier_value.is_not(None),
            ),
        )

    def chain(target, inner, ctx):
        return _exists(
            _It,
            _It.reference_type == target,
            _It.reference_id.in_(_referenced(target, inner, ctx)),
        )

    def sort():
        return _child_sort(_It.reference_id, _It)

    return match, present, chain, sort


def _column_ref(prefix: str, targets: tuple[str, ...], narrowed: str | None = None):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the list
    row. `narrowed` restricts it to one type (`patient` is `subject` resolved to a Patient)."""
    ref, type_, id_ = (
        getattr(M, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(M, f"{prefix}_identifier_system"),
        getattr(M, f"{prefix}_identifier_value"),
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
    async def fetch(session, ctx, lists):
        type_, id_ = f"{prefix}_type", f"{prefix}_id"
        ids = {
            getattr(row, id_)
            for row in lists
            if getattr(row, type_) == resource_type and getattr(row, id_)
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def _include_item(resource_type: str):
    async def fetch(session, ctx, lists):
        ids = select(_It.reference_id).where(
            _It.list_pk.in_({row.id for row in lists}),
            _It.reference_type == resource_type,
            _It.reference_id.is_not(None),
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars().all()),
        )

    return fetch


def revinclude_lists_via_column(prefix: str, resource_type: str, key):
    """_revinclude=List:subject / :patient / :encounter / :source."""

    async def fetch(session, ctx, rows):
        type_, id_ = getattr(M, f"{prefix}_type"), getattr(M, f"{prefix}_id")
        return await _fetch(
            session,
            select(M).where(
                M.tenant_id == ctx.tenant_id,
                type_ == resource_type,
                id_.in_({key(r) for r in rows}),
            ),
        )

    return fetch


def revinclude_lists_via_item(resource_type: str, key):
    """_revinclude=List:item."""

    async def fetch(session, ctx, rows):
        pks = select(_It.list_pk).where(
            _It.reference_type == resource_type,
            _It.reference_id.in_({key(r) for r in rows}),
        )
        return await _fetch(
            session, select(M).where(M.tenant_id == ctx.tenant_id, M.id.in_(pks))
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders List rows."""
    from app.fhir.mappers.list_resource import to_fhir_list_resource
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "List",
            lambda row: row.list_resource_id,
            to_fhir_list_resource,
            "lists",
        )
    )


# -- registry ------------------------------------------------------------------------------

_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_IDENTIFIER = frozenset({"text", "not", "of-type", "missing"})
_CODE = frozenset({"not", "missing"})
_STRING = frozenset({"exact", "contains", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
_IDENTIFIER_TEXT_DOC = {
    "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
}


@cache
def list_resource_search() -> SearchRegistry:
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
            "Logical id of the resource (the public list id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: M.list_resource_id,
            example="660000",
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
        token(
            "code",
            "What the purpose of this list is",
            "List.code",
            "http://loinc.org|10160-0",
        ),
        SearchParam(
            "date",
            "date",
            "When the list was prepared",
            "List.date",
            _date_match,
            lambda ctx: M.date_start.is_not(None),
            sort=lambda: M.date_start,
            example="ge2026-01-01",
        ),
        token(
            "empty-reason",
            "Why the list is empty",
            "List.emptyReason",
            "http://terminology.hl7.org/CodeSystem/list-empty-reason|nilknown",
        ),
        reference(
            "encounter",
            "Context in which the list was created",
            "List.encounter",
            _column_ref("encounter", ENCOUNTER_TYPES),
            ENCOUNTER_TYPES,
            "20001",
        ),
        SearchParam(
            "identifier",
            "token",
            "Business identifier",
            "List.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/list|LIST-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        reference(
            "item",
            "Actual entry of the list",
            "List.entry.item",
            _item_reference(),
            ITEM_TYPES,
            "Observation/160001",
        ),
        SearchParam(
            "notes",
            "string",
            "The annotation - text content (as markdown)",
            "List.note.text",
            _notes_match,
            lambda ctx: _exists(_N),
            _STRING,
            sort=lambda: _child_sort(_N.text_norm, _N),
            example="Reviewed",
        ),
        reference(
            "patient",
            "If all resources have the same subject, a patient",
            "List.subject.where(resolve() is Patient)",
            _column_ref("subject", ("Patient",), narrowed="Patient"),
            ("Patient",),
            "10001",
        ),
        reference(
            "source",
            "Who and/or what defined the list contents (aka Author)",
            "List.source",
            _column_ref("source", SOURCE_TYPES),
            SOURCE_TYPES,
            "Practitioner/30001",
        ),
        SearchParam(
            "status",
            "token",
            f"current | retired | entered-in-error (system {_STATUS_SYSTEM})",
            "List.status",
            _status_match,
            lambda ctx: M.status.is_not(None),
            _CODE,
            sort=lambda: M.status,
            example="current",
        ),
        reference(
            "subject",
            "If all resources have the same subject",
            "List.subject",
            _column_ref("subject", SUBJECT_TYPES),
            SUBJECT_TYPES,
            "Patient/10001",
        ),
        SearchParam(
            "title",
            "string",
            "Descriptive name for the list",
            "List.title",
            _title_match,
            lambda ctx: M.title.is_not(None),
            _STRING,
            sort=lambda: M.title_norm,
            example="Current medications",
        ),
    ]

    def column_includes(name, prefix, targets):
        return tuple(
            IncludeTarget("List", name, t, _include_column(prefix, t))
            for t in targets
            if t in _MODELED
        )

    return SearchRegistry(
        resource_type="List",
        params={p.name: p for p in params},
        # Σ elements in the R4 List definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"status", "mode", "title", "code", "subject", "date", "source"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"status", "mode"}),
        includes=(
            *column_includes("patient", "subject", ("Patient",)),
            *column_includes("subject", "subject", SUBJECT_TYPES),
            *column_includes("encounter", "encounter", ENCOUNTER_TYPES),
            *column_includes("source", "source", SOURCE_TYPES),
            *(
                IncludeTarget("List", "item", t, _include_item(t))
                for t in ITEM_TYPES
                if t in _MODELED
            ),
        ),
        # A List can be an entry of another List.
        revincludes=(*item_list_revincludes("List", lambda x: x.list_resource_id),),
        default_sort=lambda: [M.list_resource_id.desc()],
    )
