"""
FHIR R4 SupplyRequest search parameters (https://www.hl7.org/fhir/R4/supplyrequest.html#search)
plus the common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL,
`_sort`, `_include` / `_revinclude`, and the OpenAPI docs all come from supply_request_search()
below. R4's `subject` reads `deliverTo`, and R4 defines no `patient` parameter.

Each parameter's SQL reads only the search index (SupplyRequestModel's columns and child tables,
see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, not_, or_, select, true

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
from app.models.supply_request import (
    REFERENCE_PARAMS,
    REFERENCE_TYPES,
    REQUESTER_TYPES,
    SUBJECT_TYPES,
    SupplyRequestIdentifier,
    SupplyRequestModel,
    SupplyRequestReference,
    SupplyRequestStatus,
    SupplyRequestToken,
)
from app.repository._search_targets import MODELED

C = SupplyRequestModel
_I = SupplyRequestIdentifier
_Tk = SupplyRequestToken
_R = SupplyRequestReference
_STATUS_SYSTEM = "http://hl7.org/fhir/supplyrequest-status"
# search parameter -> (column prefix, target types) of a reference held on the row
_COLUMNS = {
    "requester": ("requester", REQUESTER_TYPES),
    "subject": ("deliver_to", SUBJECT_TYPES),
}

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
    return exists(
        select(literal(1)).where(model.supply_request_pk == C.id, *conditions)
    )


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.supply_request_pk == C.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(C.updated_at, C.created_at)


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
    return C.supply_request_id == int(token.code)


def _enum_match(column, enum, system: str):
    """A `code` with a required binding: `code` or `system|code`; another system or `|code` (no
    system) never matches; an unknown code matches nothing (rather than failing the Postgres
    enum cast). `:not` negates."""

    def match(value, modifier, ctx):
        token = parse_token(value)
        if token.system is not None and token.system != system:
            condition = false()
        elif token.code is None:
            condition = column.is_not(None)
        else:
            try:
                condition = column == enum(token.code)
            except ValueError:
                condition = false()
        if modifier == "not":
            return or_(column.is_(None), not_(condition))
        return condition

    return match


def _authored_match(value, modifier, ctx):
    return period_match(C.authored_start, C.authored_end, value)


# -- identifier and tokens ------------------------------------------------------------------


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


def _column_ref(prefix: str, targets: tuple[str, ...], narrowed: str | None = None):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the row.
    `narrowed` restricts it to one type (`patient` is `subject` resolved to a Patient)."""
    ref, type_, id_ = (
        getattr(C, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(C, f"{prefix}_identifier_system"),
        getattr(C, f"{prefix}_identifier_value"),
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


def _table_ref(param: str):
    """(match, present, chain, sort) for a repeating reference held in SupplyRequestReference
    rows."""
    filters = (_R.param == param,)
    targets = REFERENCE_TYPES[param]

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
    async def fetch(session, ctx, items):
        type_, id_ = f"{prefix}_type", f"{prefix}_id"
        ids = {
            getattr(i, id_)
            for i in items
            if getattr(i, type_) == resource_type and getattr(i, id_)
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def _include_table(param: str, resource_type: str):
    async def fetch(session, ctx, items):
        ids = select(_R.reference_id).where(
            _R.supply_request_pk.in_({i.id for i in items}),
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


def revinclude_supply_requests(param: str, resource_type: str, key):
    """_revinclude=SupplyRequest:<param>, for a parameter held in columns or in
    SupplyRequestReference rows."""

    async def fetch(session, ctx, rows):
        ids = {key(r) for r in rows}
        if param in _COLUMNS:
            prefix = _COLUMNS[param][0]
            condition = and_(
                getattr(C, f"{prefix}_type") == resource_type,
                getattr(C, f"{prefix}_id").in_(ids),
            )
        else:
            condition = C.id.in_(
                select(_R.supply_request_pk).where(
                    _R.param == param,
                    _R.reference_type == resource_type,
                    _R.reference_id.in_(ids),
                )
            )
        return await _fetch(
            session, select(C).where(C.tenant_id == ctx.tenant_id, condition)
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders SupplyRequest rows."""
    from app.fhir.mappers.supply_request import to_fhir_supply_request
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "SupplyRequest",
            lambda i: i.supply_request_id,
            to_fhir_supply_request,
            "supply-requests",
        )
    )


# -- registry ------------------------------------------------------------------------------

_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_IDENTIFIER = frozenset({"text", "not", "of-type", "missing"})
_CODE = frozenset({"not", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
_IDENTIFIER_TEXT_DOC = {
    "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
}

# reference parameter -> (description, example)
_REFERENCE_DOCS = {
    "requester": (
        "Individual making the request",
        "Practitioner/30001",
    ),
    "subject": ("The destination of the supply (deliverTo)", "Location/230000"),
    "supplier": ("Who is intended to fulfil the request", "Organization/190000"),
}


@cache
def supply_request_search() -> SearchRegistry:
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

    def reference(name, expression, parts, targets):
        match, present, chain, sort = parts
        description, example = _REFERENCE_DOCS[name]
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

    column_expressions = {
        "requester": "SupplyRequest.requester",
        "subject": "SupplyRequest.deliverTo",
    }

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public supply request id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.supply_request_id,
            example="810000",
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
            "date",
            "date",
            "When the request was made",
            "SupplyRequest.authoredOn",
            _authored_match,
            lambda ctx: or_(C.authored_start.is_not(None), C.authored_end.is_not(None)),
            sort=lambda: C.authored_start,
            example="ge2026-01-01",
        ),
        token(
            "category",
            "The kind of supply (central, non-stock, ...)",
            "SupplyRequest.category",
            "http://terminology.hl7.org/CodeSystem/supply-kind|central",
        ),
        SearchParam(
            "identifier",
            "token",
            "Business identifier for the request",
            "SupplyRequest.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/supply-request|SR-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        SearchParam(
            "status",
            "token",
            "draft | active | suspended | cancelled | completed | entered-in-error | unknown "
            f"(system {_STATUS_SYSTEM})",
            "SupplyRequest.status",
            _enum_match(C.status, SupplyRequestStatus, _STATUS_SYSTEM),
            lambda ctx: C.status.is_not(None),
            _CODE,
            sort=lambda: C.status,
            example="active",
        ),
        *(
            reference(
                name,
                column_expressions[name],
                _column_ref(prefix, targets),
                targets,
            )
            for name, (prefix, targets) in _COLUMNS.items()
        ),
        *(
            reference(
                name,
                f"SupplyRequest.{element}",
                _table_ref(name),
                REFERENCE_TYPES[name],
            )
            for name, element in REFERENCE_PARAMS.items()
        ),
    ]

    return SearchRegistry(
        resource_type="SupplyRequest",
        params={p.name: p for p in params},
        # Σ elements in the R4 SupplyRequest definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "status", "category", "priority", "quantity", "requester"}
            | {"itemCodeableConcept", "itemReference", "authoredOn", "supplier"}
            | {"occurrenceDateTime", "occurrencePeriod", "occurrenceTiming"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset(
            {"itemCodeableConcept", "itemReference", "quantity"}
        ),
        includes=(
            *(
                IncludeTarget("SupplyRequest", name, t, _include_column(prefix, t))
                for name, (prefix, targets) in _COLUMNS.items()
                for t in targets
                if t in _MODELED
            ),
            *(
                IncludeTarget("SupplyRequest", name, t, _include_table(name, t))
                for name in REFERENCE_PARAMS
                for t in REFERENCE_TYPES[name]
                if t in _MODELED
            ),
        ),
        # No R4 search parameter of another resource names a supply request.
        revincludes=(),
        default_sort=lambda: [C.supply_request_id.desc()],
    )
