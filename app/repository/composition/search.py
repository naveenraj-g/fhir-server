"""
FHIR R4 Composition search parameters (https://www.hl7.org/fhir/R4/composition.html#search) plus
the common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from composition_search() below. Same
arrangement as app.repository.provenance.search (shared token and reference tables,
Reference(Any)).

Each parameter's SQL reads only the search index (CompositionModel's columns and child tables,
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
    string_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.composition import (
    ATTESTER_TYPES,
    AUTHOR_TYPES,
    ENCOUNTER_TYPES,
    ENTRY_TYPES,
    RELATED_TYPES,
    SUBJECT_TYPES,
    CompositionConfidentiality,
    CompositionEvent,
    CompositionIdentifier,
    CompositionModel,
    CompositionReference,
    CompositionRelatesTo,
    CompositionStatus,
    CompositionToken,
)
from app.repository._composition_revinclude import related_composition_revincludes
from app.repository._search_targets import MODELED

C = CompositionModel
_I = CompositionIdentifier
_Tk = CompositionToken
_R = CompositionReference
_E = CompositionEvent
_L = CompositionRelatesTo
_STATUS_SYSTEM = "http://hl7.org/fhir/composition-status"
_CONFIDENTIALITY_SYSTEM = "http://terminology.hl7.org/CodeSystem/v3-Confidentiality"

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
    return exists(select(literal(1)).where(model.composition_pk == C.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.composition_pk == C.id, *conditions)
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
    return C.composition_id == int(token.code)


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
    return period_match(C.date_start, C.date_end, value)


def _title_match(value, modifier, ctx):
    return string_match(C.title, C.title_norm, value, modifier)


def _period_match(value, modifier, ctx):
    return _exists(_E, period_match(_E.period_start, _E.period_end, value))


# -- tokens in child tables ----------------------------------------------------------------


def _identifier_like(model, columns, *conditions):
    """(match, present) for an identifier held in `model` under `columns`: (system, value,
    type_system, type_code, type_text_norm, type_display_norm)."""
    system, ident, type_system, type_code, text_norm, display_norm = columns

    def match(value, modifier, ctx):
        if modifier == "text":
            return _exists(
                model, *conditions, token_text_match((text_norm, display_norm), value)
            )
        if modifier == "of-type":
            wanted_system, wanted_code, wanted = parse_of_type(value)
            return _exists(
                model,
                *conditions,
                type_system == wanted_system,
                type_code == wanted_code,
                ident == wanted,
            )
        return _exists(model, *conditions, token_match(system, ident, value))

    def present(ctx):
        return _exists(model, *conditions, or_(ident.is_not(None), system.is_not(None)))

    return match, present, lambda: _child_sort(ident, model, *conditions)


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


def _child_reference(model, targets: tuple[str, ...], *filters):
    """(match, present, chain, sort) for a Reference held in rows of `model` (`reference_*`
    columns) selected by `filters`."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return _exists(
                model,
                *filters,
                token_condition(
                    model.reference_identifier_system,
                    model.reference_identifier_value,
                    parse_token(value),
                ),
            )
        return _exists(
            model,
            *filters,
            reference_match(
                model.reference_type,
                model.reference_id,
                model.reference_reference,
                value,
                modifier,
                ctx,
                targets,
                str,
            ),
        )

    def present(ctx):
        return _exists(
            model,
            *filters,
            or_(
                model.reference_reference.is_not(None),
                model.reference_identifier_value.is_not(None),
            ),
        )

    def chain(target, inner, ctx):
        return _exists(
            model,
            *filters,
            model.reference_type == target,
            model.reference_id.in_(_referenced(target, inner, ctx)),
        )

    def sort():
        return _child_sort(model.reference_id, model, *filters)

    return match, present, chain, sort


def _column_ref(prefix: str, targets: tuple[str, ...], narrowed: str | None = None):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the
    composition row. `narrowed` restricts it to one type (`patient` is `subject` resolved to a
    Patient)."""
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
    async def fetch(session, ctx, compositions):
        type_, id_ = f"{prefix}_type", f"{prefix}_id"
        ids = {
            getattr(c, id_)
            for c in compositions
            if getattr(c, type_) == resource_type and getattr(c, id_)
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def _include_child(model, resource_type: str, *filters):
    async def fetch(session, ctx, compositions):
        ids = select(model.reference_id).where(
            model.composition_pk.in_({c.id for c in compositions}),
            model.reference_type == resource_type,
            model.reference_id.is_not(None),
            *filters,
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars().all()),
        )

    return fetch


def revinclude_compositions_via_column(prefix: str, resource_type: str, key):
    """_revinclude=Composition:subject / :patient / :encounter."""

    async def fetch(session, ctx, rows):
        type_, id_ = getattr(C, f"{prefix}_type"), getattr(C, f"{prefix}_id")
        return await _fetch(
            session,
            select(C).where(
                C.tenant_id == ctx.tenant_id,
                type_ == resource_type,
                id_.in_({key(r) for r in rows}),
            ),
        )

    return fetch


def _revinclude_child(model, resource_type: str, key, *filters):
    async def fetch(session, ctx, rows):
        pks = select(model.composition_pk).where(
            model.reference_type == resource_type,
            model.reference_id.in_({key(r) for r in rows}),
            *filters,
        )
        return await _fetch(
            session, select(C).where(C.tenant_id == ctx.tenant_id, C.id.in_(pks))
        )

    return fetch


def revinclude_compositions_via_reference(param: str, resource_type: str, key):
    """_revinclude=Composition:author / :attester."""
    return _revinclude_child(_R, resource_type, key, _R.param == param)


def revinclude_compositions_via_relation(key):
    """_revinclude=Composition:related-ref."""
    return _revinclude_child(_L, "Composition", key)


def _register_kind() -> None:
    """How the search engine identifies and renders Composition rows."""
    from app.fhir.mappers.composition import to_fhir_composition
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "Composition",
            lambda c: c.composition_id,
            to_fhir_composition,
            "compositions",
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
def composition_search() -> SearchRegistry:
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

    def identifier(name, description, expression, parts, example):
        match, present, sort = parts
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

    def table(param, targets):
        return _child_reference(_R, targets, _R.param == param)

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public composition id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.composition_id,
            example="650000",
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
            "attester",
            "Who attested the composition",
            "Composition.attester.party",
            table("attester", ATTESTER_TYPES),
            ATTESTER_TYPES,
            "Practitioner/30001",
        ),
        reference(
            "author",
            "Who and/or what authored the composition",
            "Composition.author",
            table("author", AUTHOR_TYPES),
            AUTHOR_TYPES,
            "Practitioner/30001",
        ),
        token(
            "category",
            "Categorization of Composition",
            "Composition.category",
            "http://loinc.org|11503-0",
        ),
        SearchParam(
            "confidentiality",
            "token",
            f"U | L | M | N | R | V (system {_CONFIDENTIALITY_SYSTEM})",
            "Composition.confidentiality",
            _enum_match(
                C.confidentiality, CompositionConfidentiality, _CONFIDENTIALITY_SYSTEM
            ),
            lambda ctx: C.confidentiality.is_not(None),
            _CODE,
            sort=lambda: C.confidentiality,
            example="N",
        ),
        token(
            "context",
            "Code(s) that apply to the event being documented",
            "Composition.event.code",
            "http://snomed.info/sct|11429006",
        ),
        SearchParam(
            "date",
            "date",
            "Composition editing time",
            "Composition.date",
            _date_match,
            lambda ctx: C.date_start.is_not(None),
            sort=lambda: C.date_start,
            example="ge2026-01-01",
        ),
        reference(
            "encounter",
            "Context of the Composition",
            "Composition.encounter",
            _column_ref("encounter", ENCOUNTER_TYPES),
            ENCOUNTER_TYPES,
            "Encounter/20001",
        ),
        reference(
            "entry",
            "A reference to data that supports this section",
            "Composition.section.entry",
            table("entry", ENTRY_TYPES),
            ENTRY_TYPES,
            "Observation/160001",
        ),
        identifier(
            "identifier",
            "Version-independent identifier for the Composition",
            "Composition.identifier",
            _identifier_like(
                _I,
                (
                    _I.system,
                    _I.value,
                    _I.type_system,
                    _I.type_code,
                    _I.type_text_norm,
                    _I.type_display_norm,
                ),
            ),
            "https://fhir-server.dev/fhir/identifier-system/composition|DOC-1",
        ),
        reference(
            "patient",
            "Who and/or what the composition is about",
            "Composition.subject.where(resolve() is Patient)",
            _column_ref("subject", ("Patient",), narrowed="Patient"),
            ("Patient",),
            "10001",
        ),
        SearchParam(
            "period",
            "date",
            "The period covered by the documentation",
            "Composition.event.period",
            _period_match,
            lambda ctx: _exists(_E),
            sort=lambda: _child_sort(_E.period_start, _E),
            example="ge2026-01-01",
        ),
        identifier(
            "related-id",
            "Target of the relationship",
            "(Composition.relatesTo.target as Identifier)",
            _identifier_like(
                _L,
                (
                    _L.identifier_system,
                    _L.identifier_value,
                    _L.identifier_type_system,
                    _L.identifier_type_code,
                    _L.identifier_type_text_norm,
                    _L.identifier_type_display_norm,
                ),
            ),
            "https://fhir-server.dev/fhir/identifier-system/composition|DOC-0",
        ),
        reference(
            "related-ref",
            "Target of the relationship",
            "(Composition.relatesTo.target as Reference)",
            _child_reference(_L, RELATED_TYPES),
            RELATED_TYPES,
            "Composition/650000",
        ),
        token(
            "section",
            "Classification of section (recommended)",
            "Composition.section.code",
            "http://loinc.org|10164-2",
        ),
        SearchParam(
            "status",
            "token",
            f"preliminary | final | amended | entered-in-error (system {_STATUS_SYSTEM})",
            "Composition.status",
            _enum_match(C.status, CompositionStatus, _STATUS_SYSTEM),
            lambda ctx: C.status.is_not(None),
            _CODE,
            sort=lambda: C.status,
            example="final",
        ),
        reference(
            "subject",
            "Who and/or what the composition is about",
            "Composition.subject",
            _column_ref("subject", SUBJECT_TYPES),
            SUBJECT_TYPES,
            "Patient/10001",
        ),
        SearchParam(
            "title",
            "string",
            "Human Readable name/title",
            "Composition.title",
            _title_match,
            lambda ctx: C.title.is_not(None),
            _STRING,
            sort=lambda: C.title_norm,
            example="Discharge summary",
        ),
        token(
            "type",
            "Kind of composition (LOINC if possible)",
            "Composition.type",
            "http://loinc.org|18842-5",
        ),
    ]

    def column_includes(name, prefix, targets):
        return tuple(
            IncludeTarget("Composition", name, t, _include_column(prefix, t))
            for t in targets
            if t in _MODELED
        )

    def table_includes(name, targets):
        return tuple(
            IncludeTarget(
                "Composition", name, t, _include_child(_R, t, _R.param == name)
            )
            for t in targets
            if t in _MODELED
        )

    return SearchRegistry(
        resource_type="Composition",
        params={p.name: p for p in params},
        # Σ elements in the R4 Composition definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {
                "identifier",
                "status",
                "type",
                "category",
                "subject",
                "encounter",
                "date",
                "author",
                "title",
                "confidentiality",
                "custodian",
                "event",
            }
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"status", "type", "date", "author", "title"}),
        includes=(
            *column_includes("patient", "subject", ("Patient",)),
            *column_includes("subject", "subject", SUBJECT_TYPES),
            *column_includes("encounter", "encounter", ENCOUNTER_TYPES),
            *table_includes("attester", ATTESTER_TYPES),
            *table_includes("author", AUTHOR_TYPES),
            *table_includes("entry", ENTRY_TYPES),
            IncludeTarget(
                "Composition",
                "related-ref",
                "Composition",
                _include_child(_L, "Composition"),
            ),
        ),
        # A Composition that relates to another one points back at it.
        revincludes=(*related_composition_revincludes(lambda c: c.composition_id),),
        default_sort=lambda: [C.composition_id.desc()],
    )
