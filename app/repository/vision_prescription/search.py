"""
FHIR R4 VisionPrescription search parameters
(https://www.hl7.org/fhir/R4/visionprescription.html#search) plus the common `_id` /
`_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`, `_include` /
`_revinclude`, and the OpenAPI docs all come from vision_prescription_search() below.

Each parameter's SQL reads only the search index (VisionPrescriptionModel's columns and child
table, see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, not_, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import (
    date_match,
    period_match,
    reference_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.vision_prescription import (
    ENCOUNTER_TYPES,
    PATIENT_TYPES,
    PRESCRIBER_TYPES,
    VisionPrescriptionIdentifier,
    VisionPrescriptionModel,
    VisionPrescriptionStatus,
)
from app.repository._care_plan_revinclude import activity_care_plan_revincludes
from app.repository._search_targets import MODELED

C = VisionPrescriptionModel
_I = VisionPrescriptionIdentifier
_STATUS_SYSTEM = "http://hl7.org/fhir/fm-status"
_COLUMNS = {
    "patient": ("patient", PATIENT_TYPES),
    "encounter": ("encounter", ENCOUNTER_TYPES),
    "prescriber": ("prescriber", PRESCRIBER_TYPES),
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
        select(literal(1)).where(model.vision_prescription_pk == C.id, *conditions)
    )


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.vision_prescription_pk == C.id, *conditions)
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
    return C.vision_prescription_id == int(token.code)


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


# -- identifier ------------------------------------------------------------------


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


def revinclude_vision_prescriptions(param: str, resource_type: str, key):
    """_revinclude=VisionPrescription:<param>."""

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
    """How the search engine identifies and renders VisionPrescription rows."""
    from app.fhir.mappers.vision_prescription import to_fhir_vision_prescription
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "VisionPrescription",
            lambda i: i.vision_prescription_id,
            to_fhir_vision_prescription,
            "vision-prescriptions",
        )
    )


# -- registry ------------------------------------------------------------------------------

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
    "encounter": ("Return prescriptions with this encounter identifier", "20001"),
    "patient": ("The identity of a patient to list dispenses for", "10001"),
    "prescriber": (
        "Who authorized the vision prescription",
        "Practitioner/30001",
    ),
}


@cache
def vision_prescription_search() -> SearchRegistry:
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
        "patient": "VisionPrescription.patient",
        "encounter": "VisionPrescription.encounter",
        "prescriber": "VisionPrescription.prescriber",
    }

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public vision prescription id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.vision_prescription_id,
            example="840000",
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
            "datewritten",
            "date",
            "Return prescriptions written on this date",
            "VisionPrescription.dateWritten",
            _datetime_match,
            lambda ctx: or_(C.date_start.is_not(None), C.date_end.is_not(None)),
            sort=lambda: C.date_start,
            example="ge2026-01-01",
        ),
        SearchParam(
            "identifier",
            "token",
            "Return prescriptions with this external identifier",
            "VisionPrescription.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/vision-prescription|VP-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        SearchParam(
            "status",
            "token",
            f"active | cancelled | draft | entered-in-error (system {_STATUS_SYSTEM})",
            "VisionPrescription.status",
            _enum_match(C.status, VisionPrescriptionStatus, _STATUS_SYSTEM),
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
        resource_type="VisionPrescription",
        params={p.name: p for p in params},
        # Σ elements in the R4 VisionPrescription definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"status", "created", "patient", "dateWritten", "prescriber"}
            | {"lensSpecification"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset(
            {"status", "created", "patient", "dateWritten", "prescriber"}
            | {"lensSpecification"}
        ),
        includes=tuple(
            IncludeTarget("VisionPrescription", name, t, _include_column(prefix, t))
            for name, (prefix, targets) in _COLUMNS.items()
            for t in targets
            if t in _MODELED
        ),
        # A CarePlan activity can name a vision prescription.
        revincludes=activity_care_plan_revincludes(
            "VisionPrescription", lambda x: x.vision_prescription_id
        ),
        default_sort=lambda: [C.vision_prescription_id.desc()],
    )
