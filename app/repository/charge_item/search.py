"""
FHIR R4 ChargeItem search parameters (https://www.hl7.org/fhir/R4/chargeitem.html#search) plus
the common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from charge_item_search() below. Same
arrangement as app.repository.claim.search, with a `number` and two `quantity` parameters.

Each parameter's SQL reads only the search index (ChargeItemModel's columns and child tables,
see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.quantity import number_range_match, quantity_match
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
from app.models.charge_item import (
    CONTEXT_TYPES,
    ENTERER_TYPES,
    ORGANIZATION_TYPES,
    REFERENCE_PARAMS,
    REFERENCE_TYPES,
    SUBJECT_TYPES,
    ChargeItemIdentifier,
    ChargeItemModel,
    ChargeItemReference,
    ChargeItemToken,
)
from app.repository._search_targets import MODELED

C = ChargeItemModel
_I = ChargeItemIdentifier
_Tk = ChargeItemToken
_R = ChargeItemReference
# search parameter -> (column prefix, target types) of a reference held on the row
_COLUMNS = {
    "subject": ("subject", SUBJECT_TYPES),
    "patient": ("subject", ("Patient",)),
    "context": ("context", CONTEXT_TYPES),
    "enterer": ("enterer", ENTERER_TYPES),
    "performing-organization": ("performing_organization", ORGANIZATION_TYPES),
    "requesting-organization": ("requesting_organization", ORGANIZATION_TYPES),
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
    return exists(select(literal(1)).where(model.charge_item_pk == C.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.charge_item_pk == C.id, *conditions)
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
    return C.charge_item_id == int(token.code)


def _occurrence_match(value, modifier, ctx):
    return period_match(C.occurrence_start, C.occurrence_end, value)


def _entered_match(value, modifier, ctx):
    return period_match(C.entered_start, C.entered_end, value)


def _factor_match(value, modifier, ctx):
    # a decimal is a point: the lower and upper bound are the same column
    return number_range_match(C.factor_override, C.factor_override, value)


def _quantity_match(value, modifier, ctx):
    return quantity_match(
        C.quantity_value, C.quantity_system, C.quantity_code, C.quantity_unit, value
    )


def _price_match(value, modifier, ctx):
    # a Money: the currency is both the code (under urn:iso:std:iso:4217) and the unit
    return quantity_match(
        C.price_value, C.price_system, C.price_code, C.price_code, value
    )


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
    """(match, present, chain, sort) for a repeating reference held in ChargeItemReference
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
            _R.charge_item_pk.in_({i.id for i in items}),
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


def revinclude_charge_items(param: str, resource_type: str, key):
    """_revinclude=ChargeItem:<param>, for a parameter held in columns or in
    ChargeItemReference rows."""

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
                select(_R.charge_item_pk).where(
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
    """How the search engine identifies and renders ChargeItem rows."""
    from app.fhir.mappers.charge_item import to_fhir_charge_item
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "ChargeItem",
            lambda i: i.charge_item_id,
            to_fhir_charge_item,
            "charge-items",
        )
    )


# -- registry ------------------------------------------------------------------------------

_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_IDENTIFIER = frozenset({"text", "not", "of-type", "missing"})
_MISSING = frozenset({"missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
_IDENTIFIER_TEXT_DOC = {
    "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
}

# reference parameter -> (description, example)
_REFERENCE_DOCS = {
    "account": ("Account to place this charge", "690000"),
    "context": ("Encounter / Episode associated with event", "Encounter/20001"),
    "enterer": ("Individual who was entering", "Practitioner/30001"),
    "patient": ("Individual service was done for/to, when a patient", "10001"),
    "performer-actor": ("Individual who was performing", "Practitioner/30001"),
    "performing-organization": ("Organization providing the charged service", "190001"),
    "requesting-organization": (
        "Organization requesting the charged service",
        "190001",
    ),
    "service": ("Which rendered service is being charged?", "Procedure/100001"),
    "subject": ("Individual service was done for/to", "Patient/10001"),
}


@cache
def charge_item_search() -> SearchRegistry:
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

    def plain(name, type_, description, expression, match, column, example):
        return SearchParam(
            name,
            type_,
            description,
            expression,
            match,
            lambda ctx: column.is_not(None),
            _MISSING,
            sort=lambda: column,
            example=example,
        )

    column_expressions = {
        "subject": "ChargeItem.subject",
        "patient": "ChargeItem.subject.where(resolve() is Patient)",
        "context": "ChargeItem.context",
        "enterer": "ChargeItem.enterer",
        "performing-organization": "ChargeItem.performingOrganization",
        "requesting-organization": "ChargeItem.requestingOrganization",
    }

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public charge item id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.charge_item_id,
            example="700000",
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
            "A code that identifies the charge, like a billing code",
            "ChargeItem.code",
            "http://snomed.info/sct|01510",
        ),
        SearchParam(
            "entered-date",
            "date",
            "Date the charge item was entered",
            "ChargeItem.enteredDate",
            _entered_match,
            lambda ctx: C.entered_start.is_not(None),
            sort=lambda: C.entered_start,
            example="ge2026-01-01",
        ),
        plain(
            "factor-override",
            "number",
            "Factor overriding the associated rules",
            "ChargeItem.factorOverride",
            _factor_match,
            C.factor_override,
            "0.8",
        ),
        SearchParam(
            "identifier",
            "token",
            "Business Identifier for item",
            "ChargeItem.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/charge-item|CI-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        SearchParam(
            "occurrence",
            "date",
            "When the charged service was applied",
            "ChargeItem.occurrence",
            _occurrence_match,
            lambda ctx: or_(
                C.occurrence_start.is_not(None), C.occurrence_end.is_not(None)
            ),
            sort=lambda: C.occurrence_start,
            example="ge2026-01-01",
        ),
        token(
            "performer-function",
            "What type of performance was done",
            "ChargeItem.performer.function",
            "http://snomed.info/sct|17561000",
        ),
        plain(
            "price-override",
            "quantity",
            "Price overriding the associated rules (the currency is the unit)",
            "ChargeItem.priceOverride",
            _price_match,
            C.price_value,
            "750|urn:iso:std:iso:4217|INR",
        ),
        plain(
            "quantity",
            "quantity",
            "Quantity of which the charge item has been serviced",
            "ChargeItem.quantity",
            _quantity_match,
            C.quantity_value,
            "2",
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
        *(
            reference(
                name, f"ChargeItem.{element}", _table_ref(name), REFERENCE_TYPES[name]
            )
            for name, element in REFERENCE_PARAMS.items()
        ),
    ]

    return SearchRegistry(
        resource_type="ChargeItem",
        params={p.name: p for p in params},
        # Σ elements in the R4 ChargeItem definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "status", "code", "subject", "context", "quantity"}
            | {"occurrenceDateTime", "occurrencePeriod", "occurrenceTiming"}
            | {"bodysite", "enterer", "enteredDate", "account"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"status", "code", "subject"}),
        includes=(
            *(
                IncludeTarget("ChargeItem", name, t, _include_column(prefix, t))
                for name, (prefix, targets) in _COLUMNS.items()
                for t in targets
                if t in _MODELED
            ),
            *(
                IncludeTarget("ChargeItem", name, t, _include_table(name, t))
                for name, targets in REFERENCE_TYPES.items()
                for t in targets
                if t in _MODELED
            ),
        ),
        # Nothing but `Provenance:target` (added to every registry) points back here.
        revincludes=(),
        default_sort=lambda: [C.charge_item_id.desc()],
    )
