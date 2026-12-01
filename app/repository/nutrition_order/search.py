"""
FHIR R4 NutritionOrder search parameters (https://www.hl7.org/fhir/R4/nutritionorder.html#search)
plus the common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL,
`_sort`, `_include` / `_revinclude`, and the OpenAPI docs all come from nutrition_order_search()
below. `instantiates-uri` and `instantiates-canonical` work as on ServiceRequest.

Each parameter's SQL reads only the search index (NutritionOrderModel's columns and child tables,
see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
import re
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
    uri_match,
)
from app.fhir.search.values import like_escape, parse_of_type, parse_token
from app.models.nutrition_order import (
    ENCOUNTER_TYPES,
    ORDERER_TYPES,
    PATIENT_TYPES,
    REFERENCE_TYPES,
    NutritionOrderIdentifier,
    NutritionOrderInstantiatesUri,
    NutritionOrderModel,
    NutritionOrderReference,
    NutritionOrderStatus,
    NutritionOrderToken,
)
from app.repository._care_plan_revinclude import activity_care_plan_revincludes
from app.repository._diagnostic_report_revinclude import reference_report_revincludes
from app.repository._observation_revinclude import reference_observation_revincludes
from app.repository._search_targets import MODELED

C = NutritionOrderModel
_I = NutritionOrderIdentifier
_Tk = NutritionOrderToken
_R = NutritionOrderReference
_STATUS_SYSTEM = "http://hl7.org/fhir/request-status"
_U = NutritionOrderInstantiatesUri
_ABSOLUTE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
# search parameter -> (column prefix, target types) of a reference held on the row
_COLUMNS = {
    "patient": ("patient", PATIENT_TYPES),
    "encounter": ("encounter", ENCOUNTER_TYPES),
    "provider": ("orderer", ORDERER_TYPES),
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
        select(literal(1)).where(model.nutrition_order_pk == C.id, *conditions)
    )


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.nutrition_order_pk == C.id, *conditions)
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
    return C.nutrition_order_id == int(token.code)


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


def _datetime_match(value, modifier, ctx):
    return period_match(C.date_start, C.date_end, value)


def _uri_match(value, modifier, ctx):
    return _exists(_U, uri_match(_U.uri, value, modifier))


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


def _canonical_param():
    """`instantiates-canonical`: the values are canonical URLs, optionally
    versioned (`url|1.0`). A search value matches a stored canonical equal to it;
    an unversioned absolute URL also matches the stored versions of that URL; a
    relative `Type/<id>` matches by its resolved type and id."""
    param = "instantiates-canonical"
    targets = REFERENCE_TYPES[param]

    def match(value, modifier, ctx):
        conditions = [
            reference_match(
                _R.reference_type,
                _R.reference_id,
                _R.reference_reference,
                value,
                modifier,
                ctx,
                targets,
                str,
            )
        ]
        if modifier is None and "|" not in value and _ABSOLUTE.match(value):
            conditions.append(
                _R.reference_reference.like(like_escape(value) + "|%", escape="\\")
            )
        return _exists(_R, _R.param == param, or_(*conditions))

    def present(ctx):
        return _exists(_R, _R.param == param)

    return (
        match,
        present,
        lambda: _child_sort(_R.reference_reference, _R, _R.param == param),
    )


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


def revinclude_nutrition_orders(param: str, resource_type: str, key):
    """_revinclude=NutritionOrder:<param>."""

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
    """How the search engine identifies and renders NutritionOrder rows."""
    from app.fhir.mappers.nutrition_order import to_fhir_nutrition_order
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "NutritionOrder",
            lambda i: i.nutrition_order_id,
            to_fhir_nutrition_order,
            "nutrition-orders",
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
    "encounter": (
        "Return nutrition orders with this encounter identifier",
        "20001",
    ),
    "patient": ("The identity of the person who requires the diet", "10001"),
    "provider": (
        "The identity of the provider who placed the nutrition order",
        "Practitioner/30001",
    ),
}


@cache
def nutrition_order_search() -> SearchRegistry:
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
        "patient": "NutritionOrder.patient",
        "encounter": "NutritionOrder.encounter",
        "provider": "NutritionOrder.orderer",
    }

    canonical_match, canonical_present, canonical_sort = _canonical_param()

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public nutrition order id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.nutrition_order_id,
            example="790000",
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
            "additive",
            "Type of module component to add to the feeding",
            "NutritionOrder.enteralFormula.additiveType",
            "http://snomed.info/sct|442561000124108",
        ),
        token(
            "formula",
            "Type of enteral or infant formula",
            "NutritionOrder.enteralFormula.baseFormulaType",
            "http://snomed.info/sct|442561000124108",
        ),
        token(
            "oraldiet",
            "Type of diet that can be consumed orally",
            "NutritionOrder.oralDiet.type",
            "http://snomed.info/sct|386619000",
        ),
        token(
            "supplement",
            "Type of supplement product requested",
            "NutritionOrder.supplement.type",
            "http://snomed.info/sct|442561000124108",
        ),
        SearchParam(
            "datetime",
            "date",
            "Return nutrition orders requested on this date",
            "NutritionOrder.dateTime",
            _datetime_match,
            lambda ctx: or_(C.date_start.is_not(None), C.date_end.is_not(None)),
            sort=lambda: C.date_start,
            example="ge2026-01-01",
        ),
        SearchParam(
            "identifier",
            "token",
            "Return nutrition orders with this external identifier",
            "NutritionOrder.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/nutrition-order|NO-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        SearchParam(
            "instantiates-canonical",
            "reference",
            "Instantiates FHIR protocol or definition (a canonical URL)",
            "NutritionOrder.instantiatesCanonical",
            canonical_match,
            canonical_present,
            frozenset({"missing"}),
            targets=REFERENCE_TYPES["instantiates-canonical"],
            sort=canonical_sort,
            example="https://fhir-server.dev/fhir/PlanDefinition/low-salt-diet",
        ),
        SearchParam(
            "instantiates-uri",
            "uri",
            "Instantiates external protocol or definition",
            "NutritionOrder.instantiatesUri",
            _uri_match,
            lambda ctx: _exists(_U),
            frozenset({"above", "below", "missing"}),
            sort=lambda: _child_sort(_U.uri, _U),
            example="https://fhir-server.dev/protocols/diet",
            modifier_docs={
                "below": "`:below` — stored URIs that start with the value.",
                "above": "`:above` — stored URIs that are a prefix of the value.",
            },
        ),
        SearchParam(
            "status",
            "token",
            "draft | active | on-hold | revoked | completed | entered-in-error | unknown "
            f"(system {_STATUS_SYSTEM})",
            "NutritionOrder.status",
            _enum_match(C.status, NutritionOrderStatus, _STATUS_SYSTEM),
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
    ]

    return SearchRegistry(
        resource_type="NutritionOrder",
        params={p.name: p for p in params},
        # Σ elements in the R4 NutritionOrder definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "instantiatesCanonical", "instantiatesUri", "instantiates"}
            | {"status", "intent", "patient", "encounter", "dateTime", "orderer"}
            | {"allergyIntolerance", "foodPreferenceModifier", "excludeFoodModifier"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"status", "intent", "patient", "dateTime"}),
        includes=tuple(
            IncludeTarget("NutritionOrder", name, t, _include_column(prefix, t))
            for name, (prefix, targets) in _COLUMNS.items()
            for t in targets
            if t in _MODELED
        ),
        # An Observation or DiagnosticReport basedOn and a CarePlan activity can name an order.
        revincludes=(
            *reference_observation_revincludes(
                "based-on", "NutritionOrder", lambda x: x.nutrition_order_id
            ),
            *reference_report_revincludes(
                "based-on", "NutritionOrder", lambda x: x.nutrition_order_id
            ),
            *activity_care_plan_revincludes(
                "NutritionOrder", lambda x: x.nutrition_order_id
            ),
        ),
        default_sort=lambda: [C.nutrition_order_id.desc()],
    )
