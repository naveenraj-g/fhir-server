"""
FHIR R4 Substance search parameters (https://www.hl7.org/fhir/R4/substance.html#search) plus
the common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from substance_search() below. Same
arrangement as app.repository.medication.search (shared token table, reference table).

Each parameter's SQL reads only the search index (SubstanceModel's columns and child tables, see
its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import exists, false, func, literal, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.quantity import quantity_match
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
from app.models.substance import (
    SUBSTANCE_REFERENCE_TYPES,
    SubstanceContainerIdentifier,
    SubstanceIdentifier,
    SubstanceInstance,
    SubstanceModel,
    SubstanceReference,
    SubstanceStatus,
    SubstanceToken,
)
from app.repository._adverse_event_revinclude import adverse_event_revincludes
from app.repository._charge_item_definition_revinclude import (
    instance_charge_item_definition_revincludes,
)
from app.repository._group_revinclude import member_group_revincludes
from app.repository._medication_knowledge_revinclude import (
    reference_medication_knowledge_revincludes,
)
from app.repository._medication_revinclude import ingredient_medication_revincludes
from app.repository._search_targets import MODELED
from app.repository._specimen_revinclude import column_specimen_revincludes
from app.repository._substance_revinclude import reference_substance_revincludes

S = SubstanceModel
_I = SubstanceIdentifier
_C = SubstanceContainerIdentifier
_Tk = SubstanceToken
_N = SubstanceInstance
_R = SubstanceReference
_STATUS_SYSTEM = "http://hl7.org/fhir/substance-status"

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
    return exists(select(literal(1)).where(model.substance_pk == S.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.substance_pk == S.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(S.updated_at, S.created_at)


def _referenced(target: str, inner, ctx):
    """ids of `target` rows (same tenant) matching a chained condition. Does not correlate to
    the outer row - it ranges over the referenced resource. The inner query is aliased by the
    correlation(None), so a Substance can chain into a Substance."""
    model, id_col = _model(target)
    return select(id_col).where(model.tenant_id == ctx.tenant_id, inner).correlate(None)


# -- parameters ----------------------------------------------------------------------------


def _id_match(value, modifier, ctx):
    token = parse_token(value)
    if (
        token.system or not (token.code or "").isdigit()
    ):  # ids are the numeric public id
        return false()
    return S.substance_id == int(token.code)


def _status_match(value, modifier, ctx):
    """`status` is a `code` bound to the substance-status system: `code` or `system|code`;
    another system or `|code` (no system) never matches; an unknown code matches nothing (rather
    than failing the Postgres enum cast)."""
    token = parse_token(value)
    if token.system is not None and token.system != _STATUS_SYSTEM:
        return false()
    if token.code is None:
        return S.status.is_not(None)
    try:
        return S.status == SubstanceStatus(token.code)
    except ValueError:
        return false()


def _identifier_param(model):
    """(match, present, sort) for an identifier parameter held in `model`."""

    def match(value, modifier, ctx):
        if modifier == "text":
            return _exists(
                model,
                token_text_match(
                    (model.type_text_norm, model.type_display_norm), value
                ),
            )
        if modifier == "of-type":
            type_system, type_code, ident = parse_of_type(value)
            return _exists(
                model,
                model.type_system == type_system,
                model.type_code == type_code,
                model.value == ident,
            )
        return _exists(model, token_match(model.system, model.value, value))

    def present(ctx):
        return _exists(model)

    return match, present, lambda: _child_sort(model.value, model)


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


def _expiry_match(value, modifier, ctx):
    # Each instance's expiry dateTime, matched as the range it covers. An instance without one
    # never matches.
    return _exists(
        _N,
        _N.expiry_start.is_not(None),
        period_match(_N.expiry_start, _N.expiry_end, value),
    )


def _quantity_match(value, modifier, ctx):
    return _exists(
        _N,
        _N.quantity_value.is_not(None),
        quantity_match(
            _N.quantity_value,
            _N.quantity_system,
            _N.quantity_code,
            _N.quantity_unit,
            value,
        ),
    )


# -- substance-reference: the reference table ----------------------------------------------


def _reference_search_param():
    """(match, present, chain, sort) for `substance-reference`."""
    targets = SUBSTANCE_REFERENCE_TYPES

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return _exists(
                _R,
                token_condition(
                    _R.reference_identifier_system,
                    _R.reference_identifier_value,
                    parse_token(value),
                ),
            )
        return _exists(
            _R,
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
            or_(
                _R.reference_reference.is_not(None),
                _R.reference_identifier_value.is_not(None),
            ),
        )

    def chain(target, inner, ctx):
        return _exists(
            _R,
            _R.reference_type == target,
            _R.reference_id.in_(_referenced(target, inner, ctx)),
        )

    return match, present, chain, lambda: _child_sort(_R.reference_id, _R)


# -- _include / _revinclude ----------------------------------------------------------------


async def _fetch(session, stmt) -> list:
    return list((await session.execute(stmt)).scalars().all())


def _include_reference(resource_type: str):
    """_include of `substance-reference`: the rows of `resource_type` the substances'
    ingredients point at."""

    async def fetch(session, ctx, substances):
        ids = select(_R.reference_id).where(
            _R.substance_pk.in_({s.id for s in substances}),
            _R.reference_type == resource_type,
            _R.reference_id.is_not(None),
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


def revinclude_substances_via_reference(resource_type: str, key):
    """_revinclude=Substance:substance-reference - substances with an ingredient pointing at
    one of these rows (matched on the public id `key(row)`)."""

    async def fetch(session, ctx, rows):
        pks = select(_R.substance_pk).where(
            _R.reference_type == resource_type,
            _R.reference_id.in_({key(r) for r in rows}),
        )
        return await _fetch(
            session, select(S).where(S.tenant_id == ctx.tenant_id, S.id.in_(pks))
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders Substance rows."""
    from app.fhir.mappers.substance import to_fhir_substance
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "Substance", lambda s: s.substance_id, to_fhir_substance, "substances"
        )
    )


# -- registry ------------------------------------------------------------------------------

_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_IDENTIFIER = frozenset({"text", "not", "of-type", "missing"})
_IDENTIFIER_TEXT_DOC = {
    "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
}


@cache
def substance_search() -> SearchRegistry:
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

    def identifier(name, description, expression, model, example):
        match, present, sort = _identifier_param(model)
        return SearchParam(
            name,
            "token",
            description,
            expression,
            match,
            present,
            _IDENTIFIER,
            sort=sort,
            example=example,
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        )

    targets = SUBSTANCE_REFERENCE_TYPES
    ref_match, ref_present, ref_chain, ref_sort = _reference_search_param()

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public substance id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: S.substance_id,
            example="640000",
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
            "category",
            "The category of the substance",
            "Substance.category",
            "http://terminology.hl7.org/CodeSystem/substance-category|drug",
        ),
        token(
            "code",
            "The code of the substance or ingredient",
            "Substance.code | (Substance.ingredient.substance as CodeableConcept)",
            "http://snomed.info/sct|387458008",
        ),
        identifier(
            "container-identifier",
            "Identifier of the package/container",
            "Substance.instance.identifier",
            _C,
            "https://fhir-server.dev/fhir/identifier-system/container|BOX-7",
        ),
        SearchParam(
            "expiry",
            "date",
            "Expiry date of package or container of substance",
            "Substance.instance.expiry",
            _expiry_match,
            lambda ctx: _exists(_N, _N.expiry_start.is_not(None)),
            sort=lambda: _child_sort(_N.expiry_start, _N),
            example="le2027-12-31",
        ),
        identifier(
            "identifier",
            "Unique identifier for the substance",
            "Substance.identifier",
            _I,
            "https://fhir-server.dev/fhir/identifier-system/substance|SUB-1",
        ),
        SearchParam(
            "quantity",
            "quantity",
            "Amount of substance in the package",
            "Substance.instance.quantity",
            _quantity_match,
            lambda ctx: _exists(_N, _N.quantity_value.is_not(None)),
            sort=lambda: _child_sort(_N.quantity_value, _N),
            example="ge500|http://unitsofmeasure.org|mL",
        ),
        SearchParam(
            "status",
            "token",
            f"active | inactive | entered-in-error (system {_STATUS_SYSTEM})",
            "Substance.status",
            _status_match,
            lambda ctx: S.status.is_not(None),
            frozenset({"not", "missing"}),
            sort=lambda: S.status,
            example="active",
        ),
        SearchParam(
            "substance-reference",
            "reference",
            "A component of the substance",
            "(Substance.ingredient.substance as Reference)",
            ref_match,
            ref_present,
            frozenset({"identifier", "missing"}),
            targets=targets,
            chain=ref_chain,
            chain_targets={t: _registry_of(t) for t in targets if t in _MODELED},
            sort=ref_sort,
            example="Substance/640000",
            modifier_docs={
                "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
            },
        ),
    ]

    key = lambda s: s.substance_id
    return SearchRegistry(
        resource_type="Substance",
        params={p.name: p for p in params},
        # Σ elements in the R4 Substance definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {
                "identifier",
                "status",
                "category",
                "code",
                "description",
                "instance",
                "ingredient",
            }
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"code"}),
        includes=tuple(
            IncludeTarget("Substance", "substance-reference", t, _include_reference(t))
            for t in targets
            if t in _MODELED
        ),
        # The resources whose reference parameters can name a Substance.
        revincludes=(
            *instance_charge_item_definition_revincludes("Substance", key),
            *adverse_event_revincludes(
                ("substance",), "Substance", lambda x: x.substance_id
            ),
            *reference_substance_revincludes("Substance", key),
            *ingredient_medication_revincludes("Substance", key),
            *reference_medication_knowledge_revincludes("ingredient", "Substance", key),
            *member_group_revincludes("Substance", key),
            *column_specimen_revincludes(("subject",), "subject", "Substance", key),
        ),
        default_sort=lambda: [S.substance_id.desc()],
    )
