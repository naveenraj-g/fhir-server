"""
FHIR R4 ExplanationOfBenefit search parameters
(https://www.hl7.org/fhir/R4/explanationofbenefit.html#search) plus the common `_id` /
`_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`, `_include` /
`_revinclude`, and the OpenAPI docs all come from explanation_of_benefit_search() below. Same
arrangement as app.repository.claim.search.

Each parameter's SQL reads only the search index (ExplanationOfBenefitModel's columns and child
tables, see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import (
    date_match,
    period_match,
    reference_match,
    string_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.explanation_of_benefit import (
    CLAIM_TYPES,
    ENTERER_TYPES,
    FACILITY_TYPES,
    PATIENT_TYPES,
    PAYEE_TYPES,
    PROVIDER_TYPES,
    REFERENCE_PARAMS,
    REFERENCE_TYPES,
    ExplanationOfBenefitIdentifier,
    ExplanationOfBenefitModel,
    ExplanationOfBenefitReference,
    ExplanationOfBenefitStatus,
)
from app.repository._search_targets import MODELED

C = ExplanationOfBenefitModel
_I = ExplanationOfBenefitIdentifier
_R = ExplanationOfBenefitReference
_STATUS_SYSTEM = "http://hl7.org/fhir/explanationofbenefit-status"
# the parameters held as `{param}_*` columns on the explanation of benefit row
_COLUMNS = {
    "patient": PATIENT_TYPES,
    "claim": CLAIM_TYPES,
    "enterer": ENTERER_TYPES,
    "provider": PROVIDER_TYPES,
    "facility": FACILITY_TYPES,
    "payee": PAYEE_TYPES,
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
    return exists(select(literal(1)).where(model.benefit_pk == C.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.benefit_pk == C.id, *conditions)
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
    return C.explanation_of_benefit_id == int(token.code)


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


def _created_match(value, modifier, ctx):
    return period_match(C.created_start, C.created_end, value)


def _disposition_match(value, modifier, ctx):
    return string_match(C.disposition, C.disposition_norm, value, modifier)


# -- identifier ----------------------------------------------------------------------------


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


def _column_ref(prefix: str, targets: tuple[str, ...]):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the
    row."""
    ref, type_, id_ = (
        getattr(C, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(C, f"{prefix}_identifier_system"),
        getattr(C, f"{prefix}_identifier_value"),
    )

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return token_condition(ident_system, ident_value, parse_token(value))
        return reference_match(type_, id_, ref, value, modifier, ctx, targets, str)

    def present(ctx):
        return or_(ref.is_not(None), ident_value.is_not(None))

    def chain(target, inner, ctx):
        return and_(type_ == target, id_.in_(_referenced(target, inner, ctx)))

    return match, present, chain, lambda: id_


def _table_ref(param: str):
    """(match, present, chain, sort) for a repeating reference held in ExplanationOfBenefitReference rows."""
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
    async def fetch(session, ctx, benefits):
        type_, id_ = f"{prefix}_type", f"{prefix}_id"
        ids = {
            getattr(c, id_)
            for c in benefits
            if getattr(c, type_) == resource_type and getattr(c, id_)
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def _include_table(param: str, resource_type: str):
    async def fetch(session, ctx, benefits):
        ids = select(_R.reference_id).where(
            _R.benefit_pk.in_({c.id for c in benefits}),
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


def revinclude_explanation_of_benefits(param: str, resource_type: str, key):
    """_revinclude=ExplanationOfBenefit:<param>, for a parameter held in columns or in ExplanationOfBenefitReference rows."""

    async def fetch(session, ctx, rows):
        ids = {key(r) for r in rows}
        if param in _COLUMNS:
            condition = and_(
                getattr(C, f"{param}_type") == resource_type,
                getattr(C, f"{param}_id").in_(ids),
            )
        else:
            condition = C.id.in_(
                select(_R.benefit_pk).where(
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
    """How the search engine identifies and renders ExplanationOfBenefit rows."""
    from app.fhir.mappers.explanation_of_benefit import to_fhir_explanation_of_benefit
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "ExplanationOfBenefit",
            lambda c: c.explanation_of_benefit_id,
            to_fhir_explanation_of_benefit,
            "explanation-of-benefits",
        )
    )


# -- registry ------------------------------------------------------------------------------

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

# parameter -> (description, example)
_REFERENCE_DOCS = {
    "care-team": ("Member of the CareTeam", "Practitioner/30001"),
    "claim": ("The reference to the claim", "170000"),
    "coverage": ("The plan under which the claim was adjudicated", "240001"),
    "encounter": ("Encounters associated with a billed line item", "20001"),
    "enterer": (
        "The party responsible for the entry of the Claim",
        "Practitioner/30001",
    ),
    "facility": ("Facility responsible for the goods and services", "230000"),
    "patient": ("The reference to the patient", "10001"),
    "payee": (
        "The party receiving any payment for the Claim",
        "Patient/10001",
    ),
    "provider": ("The reference to the provider", "Organization/190001"),
    "item-udi": ("UDI associated with a line item product or service", "630000"),
    "detail-udi": (
        "UDI associated with a line item, detail product or service",
        "630000",
    ),
    "subdetail-udi": (
        "UDI associated with a line item, detail, subdetail product or service",
        "630000",
    ),
    "procedure-udi": ("UDI associated with a procedure", "630000"),
}


@cache
def explanation_of_benefit_search() -> SearchRegistry:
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

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public explanation of benefit id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.explanation_of_benefit_id,
            example="720000",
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
            "created",
            "date",
            "The creation date for the EOB",
            "ExplanationOfBenefit.created",
            _created_match,
            lambda ctx: C.created_start.is_not(None),
            sort=lambda: C.created_start,
            example="ge2026-01-01",
        ),
        SearchParam(
            "disposition",
            "string",
            "The contents of the disposition message",
            "ExplanationOfBenefit.disposition",
            _disposition_match,
            lambda ctx: C.disposition.is_not(None),
            _STRING,
            sort=lambda: C.disposition_norm,
            example="settled",
        ),
        SearchParam(
            "identifier",
            "token",
            "The business identifier of the Explanation of Benefit",
            "ExplanationOfBenefit.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/eob|EOB-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        SearchParam(
            "status",
            "token",
            f"active | cancelled | draft | entered-in-error (system {_STATUS_SYSTEM})",
            "ExplanationOfBenefit.status",
            _enum_match(C.status, ExplanationOfBenefitStatus, _STATUS_SYSTEM),
            lambda ctx: C.status.is_not(None),
            _CODE,
            sort=lambda: C.status,
            example="active",
        ),
        *(
            reference(
                name,
                "ExplanationOfBenefit.payee.party"
                if name == "payee"
                else f"ExplanationOfBenefit.{name}",
                _column_ref(name, targets),
                targets,
            )
            for name, targets in _COLUMNS.items()
        ),
        *(
            reference(
                name,
                f"ExplanationOfBenefit.{element}",
                _table_ref(name),
                REFERENCE_TYPES[name],
            )
            for name, element in REFERENCE_PARAMS.items()
        ),
    ]

    return SearchRegistry(
        resource_type="ExplanationOfBenefit",
        params={p.name: p for p in params},
        # Σ elements in the R4 ExplanationOfBenefit definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "status", "type", "use", "patient", "billablePeriod"}
            | {"created", "insurer", "provider", "outcome", "insurance"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset(
            {"status", "type", "use", "patient", "created", "insurer", "provider"}
            | {"outcome", "insurance"}
        ),
        includes=(
            *(
                IncludeTarget("ExplanationOfBenefit", name, t, _include_column(name, t))
                for name, targets in _COLUMNS.items()
                for t in targets
                if t in _MODELED
            ),
            *(
                IncludeTarget("ExplanationOfBenefit", name, t, _include_table(name, t))
                for name, targets in REFERENCE_TYPES.items()
                for t in targets
                if t in _MODELED
            ),
        ),
        # Nothing but `Provenance:target` (added to every registry) points back here.
        revincludes=(),
        default_sort=lambda: [C.explanation_of_benefit_id.desc()],
    )
