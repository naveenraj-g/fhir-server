"""
FHIR R4 DeviceUseStatement search parameters
(https://www.hl7.org/fhir/R4/deviceusestatement.html#search) plus the common `_id` /
`_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`, `_include` /
`_revinclude`, and the OpenAPI docs all come from device_use_statement_search() below.

Each parameter's SQL reads only the search index (DeviceUseStatementModel's columns and child
table, see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import (
    date_match,
    reference_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.device_use_statement import (
    DEVICE_TYPES,
    SUBJECT_TYPES,
    DeviceUseStatementIdentifier,
    DeviceUseStatementModel,
)
from app.repository._search_targets import MODELED

C = DeviceUseStatementModel
_I = DeviceUseStatementIdentifier
# search parameter -> (column prefix, target types) of a reference held on the row
_COLUMNS = {
    "subject": ("subject", SUBJECT_TYPES),
    "patient": ("subject", ("Patient",)),
    "device": ("device", DEVICE_TYPES),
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
        select(literal(1)).where(model.device_use_statement_pk == C.id, *conditions)
    )


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.device_use_statement_pk == C.id, *conditions)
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
    return C.device_use_statement_id == int(token.code)


# -- identifier ---------------------------------------------------------------------------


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


def revinclude_device_use_statements(param: str, resource_type: str, key):
    """_revinclude=DeviceUseStatement:<param>."""

    async def fetch(session, ctx, rows):
        ids = {key(r) for r in rows}
        prefix = _COLUMNS[param][0]
        condition = and_(
            getattr(C, f"{prefix}_type") == resource_type,
            getattr(C, f"{prefix}_id").in_(ids),
        )
        return await _fetch(
            session, select(C).where(C.tenant_id == ctx.tenant_id, condition)
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders DeviceUseStatement rows."""
    from app.fhir.mappers.device_use_statement import to_fhir_device_use_statement
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "DeviceUseStatement",
            lambda i: i.device_use_statement_id,
            to_fhir_device_use_statement,
            "device-use-statements",
        )
    )


# -- registry ------------------------------------------------------------------------------

_IDENTIFIER = frozenset({"text", "not", "of-type", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
_IDENTIFIER_TEXT_DOC = {
    "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
}

# reference parameter -> (description, example)
_REFERENCE_DOCS = {
    "device": ("Search by device", "630000"),
    "patient": ("Search by subject - a patient", "10001"),
    "subject": ("Search by subject", "Patient/10001"),
}


@cache
def device_use_statement_search() -> SearchRegistry:
    _register_kind()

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
        "subject": "DeviceUseStatement.subject",
        "patient": "DeviceUseStatement.subject.where(resolve() is Patient)",
        "device": "DeviceUseStatement.device",
    }

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public device use statement id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.device_use_statement_id,
            example="770000",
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
            "identifier",
            "token",
            "Search by identifier",
            "DeviceUseStatement.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/device-use-statement|DUS-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        *(
            reference(
                name,
                column_expressions[name],
                _column_ref(
                    prefix, targets, narrowed="Patient" if name == "patient" else None
                ),
                targets,
            )
            for name, (prefix, targets) in _COLUMNS.items()
        ),
    ]

    return SearchRegistry(
        resource_type="DeviceUseStatement",
        params={p.name: p for p in params},
        # Σ elements in the R4 DeviceUseStatement definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "basedOn", "status", "subject", "derivedFrom"}
            | {"timingTiming", "timingPeriod", "timingDateTime", "recordedOn"}
            | {"source", "device", "reasonCode", "bodySite"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"status", "subject", "device"}),
        includes=tuple(
            IncludeTarget("DeviceUseStatement", name, t, _include_column(prefix, t))
            for name, (prefix, targets) in _COLUMNS.items()
            for t in targets
            if t in _MODELED
        ),
        default_sort=lambda: [C.device_use_statement_id.desc()],
    )
