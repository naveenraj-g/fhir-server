"""
FHIR R4 AdverseEvent search parameters (https://www.hl7.org/fhir/R4/adverseevent.html#search)
plus the common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL,
`_sort`, `_include` / `_revinclude`, and the OpenAPI docs all come from adverse_event_search()
below. R4 defines no `identifier` or `patient` parameter; `substance` reads
`suspectEntity.instance`.

Each parameter's SQL reads only the search index (AdverseEventModel's columns and child tables,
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
)
from app.fhir.search.values import parse_token
from app.models.adverse_event import (
    LOCATION_TYPES,
    RECORDER_TYPES,
    REFERENCE_PARAMS,
    REFERENCE_TYPES,
    SUBJECT_TYPES,
    AdverseEventActuality,
    AdverseEventModel,
    AdverseEventReference,
    AdverseEventToken,
)
from app.repository._search_targets import MODELED

C = AdverseEventModel
_Tk = AdverseEventToken
_R = AdverseEventReference
_ACTUALITY_SYSTEM = "http://hl7.org/fhir/adverse-event-actuality"
# search parameter -> (column prefix, target types) of a reference held on the row
_COLUMNS = {
    "subject": ("subject", SUBJECT_TYPES),
    "location": ("location", LOCATION_TYPES),
    "recorder": ("recorder", RECORDER_TYPES),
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
    return exists(select(literal(1)).where(model.adverse_event_pk == C.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.adverse_event_pk == C.id, *conditions)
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
    return C.adverse_event_id == int(token.code)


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


def _date_range_match(value, modifier, ctx):
    return period_match(C.date_start, C.date_end, value)


# -- tokens ------------------------------------------------------------------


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
    """(match, present, chain, sort) for a repeating reference held in AdverseEventReference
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
            _R.adverse_event_pk.in_({i.id for i in items}),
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


def revinclude_adverse_events(param: str, resource_type: str, key):
    """_revinclude=AdverseEvent:<param>, for a parameter held in columns or in
    AdverseEventReference rows."""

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
                select(_R.adverse_event_pk).where(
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
    """How the search engine identifies and renders AdverseEvent rows."""
    from app.fhir.mappers.adverse_event import to_fhir_adverse_event
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "AdverseEvent",
            lambda i: i.adverse_event_id,
            to_fhir_adverse_event,
            "adverse-events",
        )
    )


# -- registry ------------------------------------------------------------------------------

_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_CODE = frozenset({"not", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
# reference parameter -> (description, example)
_REFERENCE_DOCS = {
    "location": ("Location where the adverse event occurred", "230000"),
    "recorder": ("Who recorded the adverse event", "Practitioner/30001"),
    "resultingcondition": (
        "Effect on the subject due to this event",
        "120000",
    ),
    "study": ("The research study the subject is enrolled in", "ResearchStudy/1"),
    "subject": ("Subject impacted by the event", "Patient/10001"),
    "substance": (
        "The suspected agent causing the adverse event",
        "Medication/250000",
    ),
}


@cache
def adverse_event_search() -> SearchRegistry:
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
        "subject": "AdverseEvent.subject",
        "location": "AdverseEvent.location",
        "recorder": "AdverseEvent.recorder",
    }

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public adverse event id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.adverse_event_id,
            example="830000",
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
            "actuality",
            "token",
            f"actual | potential (system {_ACTUALITY_SYSTEM})",
            "AdverseEvent.actuality",
            _enum_match(C.actuality, AdverseEventActuality, _ACTUALITY_SYSTEM),
            lambda ctx: C.actuality.is_not(None),
            _CODE,
            sort=lambda: C.actuality,
            example="actual",
        ),
        SearchParam(
            "date",
            "date",
            "When the event occurred",
            "AdverseEvent.date",
            _date_range_match,
            lambda ctx: or_(C.date_start.is_not(None), C.date_end.is_not(None)),
            sort=lambda: C.date_start,
            example="ge2026-01-01",
        ),
        token(
            "category",
            "The category of the event",
            "AdverseEvent.category",
            "http://terminology.hl7.org/CodeSystem/adverse-event-category|product-use-error",
        ),
        token(
            "event",
            "The type of event",
            "AdverseEvent.event",
            "http://snomed.info/sct|304386008",
        ),
        token(
            "seriousness",
            "Seriousness of the event",
            "AdverseEvent.seriousness",
            "http://terminology.hl7.org/CodeSystem/adverse-event-seriousness|Serious",
        ),
        token(
            "severity",
            "Severity of the event",
            "AdverseEvent.severity",
            "http://terminology.hl7.org/CodeSystem/adverse-event-severity|severe",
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
                f"AdverseEvent.{element}",
                _table_ref(name),
                REFERENCE_TYPES[name],
            )
            for name, element in REFERENCE_PARAMS.items()
        ),
    ]

    return SearchRegistry(
        resource_type="AdverseEvent",
        params={p.name: p for p in params},
        # Σ elements in the R4 AdverseEvent definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "actuality", "category", "event", "subject", "encounter"}
            | {"date", "detected", "recordedDate", "resultingCondition", "location"}
            | {"seriousness", "severity", "outcome", "recorder", "contributor"}
            | {"suspectEntity", "subjectMedicalHistory", "referenceDocument", "study"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"actuality", "subject"}),
        includes=(
            *(
                IncludeTarget("AdverseEvent", name, t, _include_column(prefix, t))
                for name, (prefix, targets) in _COLUMNS.items()
                for t in targets
                if t in _MODELED
            ),
            *(
                IncludeTarget("AdverseEvent", name, t, _include_table(name, t))
                for name in REFERENCE_PARAMS
                for t in REFERENCE_TYPES[name]
                if t in _MODELED
            ),
        ),
        # No R4 search parameter of another resource names an adverse event.
        revincludes=(),
        default_sort=lambda: [C.adverse_event_id.desc()],
    )
