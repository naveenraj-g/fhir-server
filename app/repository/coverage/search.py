"""
FHIR R4 Coverage search parameters (https://www.hl7.org/fhir/R4/coverage.html#search) plus the
common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from coverage_search() below. Same
arrangement as app.repository.list_resource.search.

Each parameter's SQL reads only the search index (CoverageModel's columns and child tables, see
its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import (
    coded_token_match,
    date_match,
    reference_match,
    string_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.coverage import (
    BENEFICIARY_TYPES,
    PAYOR_TYPES,
    POLICY_HOLDER_TYPES,
    SUBSCRIBER_TYPES,
    CoverageClassValue,
    CoverageIdentifier,
    CoverageModel,
    CoveragePayor,
    CoverageStatus,
    CoverageToken,
)
from app.repository._device_request_revinclude import device_request_revincludes
from app.repository._explanation_of_benefit_revinclude import (
    explanation_of_benefit_revincludes,
)
from app.repository._search_targets import MODELED

C = CoverageModel
_I = CoverageIdentifier
_Tk = CoverageToken
_Pa = CoveragePayor
_V = CoverageClassValue
_STATUS_SYSTEM = "http://hl7.org/fhir/fm-status"
# search parameter -> the column prefix of the 0..1 reference it reads
_COLUMNS = {
    "beneficiary": "beneficiary",
    "patient": "beneficiary",
    "subscriber": "subscriber",
    "policy-holder": "policy_holder",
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
    return exists(select(literal(1)).where(model.coverage_pk == C.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.coverage_pk == C.id, *conditions)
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
    return C.coverage_id == int(token.code)


def _status_match(value, modifier, ctx):
    """A `code` with a required binding: `code` or `system|code`; another system or `|code` (no
    system) never matches; an unknown code matches nothing (rather than failing the Postgres
    enum cast)."""
    token = parse_token(value)
    if token.system is not None and token.system != _STATUS_SYSTEM:
        return false()
    if token.code is None:
        return C.status.is_not(None)
    try:
        return C.status == CoverageStatus(token.code)
    except ValueError:
        return false()


def _dependent_match(value, modifier, ctx):
    return string_match(C.dependent, C.dependent_norm, value, modifier)


def _class_value_match(value, modifier, ctx):
    return _exists(_V, string_match(_V.value, _V.value_norm, value, modifier))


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


def _payor_reference():
    """(match, present, chain, sort) for `payor`, held in CoveragePayor rows."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return _exists(
                _Pa,
                token_condition(
                    _Pa.reference_identifier_system,
                    _Pa.reference_identifier_value,
                    parse_token(value),
                ),
            )
        return _exists(
            _Pa,
            reference_match(
                _Pa.reference_type,
                _Pa.reference_id,
                _Pa.reference_reference,
                value,
                modifier,
                ctx,
                PAYOR_TYPES,
                str,
            ),
        )

    def present(ctx):
        return _exists(
            _Pa,
            or_(
                _Pa.reference_reference.is_not(None),
                _Pa.reference_identifier_value.is_not(None),
            ),
        )

    def chain(target, inner, ctx):
        return _exists(
            _Pa,
            _Pa.reference_type == target,
            _Pa.reference_id.in_(_referenced(target, inner, ctx)),
        )

    def sort():
        return _child_sort(_Pa.reference_id, _Pa)

    return match, present, chain, sort


def _column_ref(prefix: str, targets: tuple[str, ...]):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the
    coverage row."""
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
    async def fetch(session, ctx, coverages):
        type_, id_ = f"{prefix}_type", f"{prefix}_id"
        ids = {
            getattr(c, id_)
            for c in coverages
            if getattr(c, type_) == resource_type and getattr(c, id_)
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def _include_payor(resource_type: str):
    async def fetch(session, ctx, coverages):
        ids = select(_Pa.reference_id).where(
            _Pa.coverage_pk.in_({c.id for c in coverages}),
            _Pa.reference_type == resource_type,
            _Pa.reference_id.is_not(None),
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars().all()),
        )

    return fetch


def revinclude_coverages(param: str, resource_type: str, key):
    """_revinclude=Coverage:beneficiary / :patient / :subscriber / :policy-holder / :payor."""

    async def fetch(session, ctx, rows):
        ids = {key(r) for r in rows}
        if param == "payor":
            condition = C.id.in_(
                select(_Pa.coverage_pk).where(
                    _Pa.reference_type == resource_type, _Pa.reference_id.in_(ids)
                )
            )
        else:
            prefix = _COLUMNS[param]
            condition = and_(
                getattr(C, f"{prefix}_type") == resource_type,
                getattr(C, f"{prefix}_id").in_(ids),
            )
        return await _fetch(
            session, select(C).where(C.tenant_id == ctx.tenant_id, condition)
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders Coverage rows."""
    from app.fhir.mappers.coverage import to_fhir_coverage
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "Coverage",
            lambda c: c.coverage_id,
            to_fhir_coverage,
            "coverages",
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
def coverage_search() -> SearchRegistry:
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
            "Logical id of the resource (the public coverage id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.coverage_id,
            example="240000",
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
            "beneficiary",
            "Covered party",
            "Coverage.beneficiary",
            _column_ref("beneficiary", BENEFICIARY_TYPES),
            BENEFICIARY_TYPES,
            "10001",
        ),
        token(
            "class-type",
            "Coverage class (eg. plan, group)",
            "Coverage.class.type",
            "http://terminology.hl7.org/CodeSystem/coverage-class|group",
        ),
        SearchParam(
            "class-value",
            "string",
            "Value of the class (eg. Plan number, group number)",
            "Coverage.class.value",
            _class_value_match,
            lambda ctx: _exists(_V),
            _STRING,
            sort=lambda: _child_sort(_V.value_norm, _V),
            example="CB135",
        ),
        SearchParam(
            "dependent",
            "string",
            "Dependent number",
            "Coverage.dependent",
            _dependent_match,
            lambda ctx: C.dependent.is_not(None),
            _STRING,
            sort=lambda: C.dependent_norm,
            example="01",
        ),
        SearchParam(
            "identifier",
            "token",
            "The primary identifier of the insured and the coverage",
            "Coverage.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/coverage|COV-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        reference(
            "patient",
            "Retrieve coverages for a patient",
            "Coverage.beneficiary",
            _column_ref("beneficiary", BENEFICIARY_TYPES),
            BENEFICIARY_TYPES,
            "10001",
        ),
        reference(
            "payor",
            "The identity of the insurer or party paying for services",
            "Coverage.payor",
            _payor_reference(),
            PAYOR_TYPES,
            "Organization/190001",
        ),
        reference(
            "policy-holder",
            "Reference to the policyholder",
            "Coverage.policyHolder",
            _column_ref("policy_holder", POLICY_HOLDER_TYPES),
            POLICY_HOLDER_TYPES,
            "Organization/190001",
        ),
        SearchParam(
            "status",
            "token",
            f"active | cancelled | draft | entered-in-error (system {_STATUS_SYSTEM})",
            "Coverage.status",
            _status_match,
            lambda ctx: C.status.is_not(None),
            _CODE,
            sort=lambda: C.status,
            example="active",
        ),
        reference(
            "subscriber",
            "Reference to the subscriber",
            "Coverage.subscriber",
            _column_ref("subscriber", SUBSCRIBER_TYPES),
            SUBSCRIBER_TYPES,
            "Patient/10001",
        ),
        token(
            "type",
            "The kind of coverage (health plan, auto, Workers Compensation)",
            "Coverage.type",
            "http://terminology.hl7.org/CodeSystem/v3-ActCode|EHCPOL",
        ),
    ]

    def column_includes(name, prefix, targets):
        return tuple(
            IncludeTarget("Coverage", name, t, _include_column(prefix, t))
            for t in targets
            if t in _MODELED
        )

    return SearchRegistry(
        resource_type="Coverage",
        params={p.name: p for p in params},
        # Σ elements in the R4 Coverage definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "status", "type", "policyHolder", "subscriber"}
            | {"subscriberId", "beneficiary", "dependent", "period", "payor"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"status", "beneficiary", "payor"}),
        includes=(
            *column_includes("patient", "beneficiary", BENEFICIARY_TYPES),
            *column_includes("beneficiary", "beneficiary", BENEFICIARY_TYPES),
            *column_includes("subscriber", "subscriber", SUBSCRIBER_TYPES),
            *column_includes("policy-holder", "policy_holder", POLICY_HOLDER_TYPES),
            *(
                IncludeTarget("Coverage", "payor", t, _include_payor(t))
                for t in PAYOR_TYPES
                if t in _MODELED
            ),
        ),
        # Nothing but `Provenance:target` (added to every registry) points back here.
        revincludes=(
            *device_request_revincludes(
                ("insurance",), "Coverage", lambda x: x.coverage_id
            ),
            *explanation_of_benefit_revincludes(
                ("coverage",), "Coverage", lambda x: x.coverage_id
            ),
        ),
        default_sort=lambda: [C.coverage_id.desc()],
    )
