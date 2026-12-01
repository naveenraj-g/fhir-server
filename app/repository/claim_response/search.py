"""
FHIR R4 ClaimResponse search parameters
(https://www.hl7.org/fhir/R4/claimresponse.html#search) plus the common `_id` /
`_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`, `_include` /
`_revinclude`, and the OpenAPI docs all come from claim_response_search() below.
Same arrangement as app.repository.coverage.search.

Each parameter's SQL reads only the search index (the model's columns and identifier table) -
never `content`.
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
from app.models.claim_response import (
    INSURER_TYPES,
    PATIENT_TYPES,
    REQUEST_TYPES,
    REQUESTOR_TYPES,
    ClaimResponseIdentifier,
    ClaimResponseModel,
    ClaimResponseOutcome,
    ClaimResponseStatus,
    ClaimResponseUse,
)
from app.repository._device_request_revinclude import device_request_revincludes
from app.repository._payment_notice_revinclude import payment_notice_revincludes
from app.repository._search_targets import MODELED

M = ClaimResponseModel
_I = ClaimResponseIdentifier
_STATUS_SYSTEM = "http://hl7.org/fhir/fm-status"
_OUTCOME_SYSTEM = "http://hl7.org/fhir/remittance-outcome"
_USE_SYSTEM = "http://hl7.org/fhir/claim-use"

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


def _exists(*conditions):
    """Correlated EXISTS against the identifier index table."""
    return exists(select(literal(1)).where(_I.claim_response_pk == M.id, *conditions))


def last_updated():
    return func.coalesce(M.updated_at, M.created_at)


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
    return M.claim_response_id == int(token.code)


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


def _payment_date_match(value, modifier, ctx):
    return period_match(M.payment_date_start, M.payment_date_end, value)


def _disposition_match(value, modifier, ctx):
    return string_match(M.disposition, M.disposition_norm, value, modifier)


def _created_match(value, modifier, ctx):
    return period_match(M.created_start, M.created_end, value)


# -- identifier ----------------------------------------------------------------------------


def _identifier_match(value, modifier, ctx):
    if modifier == "text":
        return _exists(
            token_text_match((_I.type_text_norm, _I.type_display_norm), value)
        )
    if modifier == "of-type":
        system, code, wanted = parse_of_type(value)
        return _exists(
            _I.type_system == system, _I.type_code == code, _I.value == wanted
        )
    return _exists(token_match(_I.system, _I.value, value))


def _identifier_present(ctx):
    return _exists(or_(_I.value.is_not(None), _I.system.is_not(None)))


def _identifier_sort():
    """Several identifiers per resource: the smallest ascending, the largest descending."""

    def agg(fn):
        return (
            select(fn(_I.value)).where(_I.claim_response_pk == M.id).scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


# -- references ----------------------------------------------------------------------------


def _column_ref(prefix: str, targets: tuple[str, ...]):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the
    resource's row."""
    ref, type_, id_ = (
        getattr(M, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(M, f"{prefix}_identifier_system"),
        getattr(M, f"{prefix}_identifier_value"),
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


def _include_column(prefix: str, resource_type: str):
    async def fetch(session, ctx, rows):
        type_, id_ = f"{prefix}_type", f"{prefix}_id"
        ids = {
            getattr(row, id_)
            for row in rows
            if getattr(row, type_) == resource_type and getattr(row, id_)
        }
        if not ids:
            return []
        model, id_col = _model(resource_type)
        return await _fetch(
            session,
            select(model).where(model.tenant_id == ctx.tenant_id, id_col.in_(ids)),
        )

    return fetch


def revinclude_responses(param: str, resource_type: str, key):
    """_revinclude=ClaimResponse:patient / :request / :requestor /
    :insurer (each parameter is the column prefix of its reference)."""

    async def fetch(session, ctx, rows):
        return await _fetch(
            session,
            select(M).where(
                M.tenant_id == ctx.tenant_id,
                getattr(M, f"{param}_type") == resource_type,
                getattr(M, f"{param}_id").in_({key(r) for r in rows}),
            ),
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders these rows."""
    from app.fhir.mappers.claim_response import (
        to_fhir_claim_response,
    )
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "ClaimResponse",
            lambda row: row.claim_response_id,
            to_fhir_claim_response,
            "claim-responses",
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


@cache
def claim_response_search() -> SearchRegistry:
    _register_kind()

    def reference(name, description, expression, targets, example):
        match, present, chain, sort = _column_ref(name, targets)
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
            "Logical id of the resource (the public claim response id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: M.claim_response_id,
            example="180000",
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
            "The creation date",
            "ClaimResponse.created",
            _created_match,
            lambda ctx: M.created_start.is_not(None),
            sort=lambda: M.created_start,
            example="ge2026-01-01",
        ),
        SearchParam(
            "disposition",
            "string",
            "The contents of the disposition message",
            "ClaimResponse.disposition",
            _disposition_match,
            lambda ctx: M.disposition.is_not(None),
            _STRING,
            sort=lambda: M.disposition_norm,
            example="Policy is in force",
        ),
        SearchParam(
            "identifier",
            "token",
            "The business identifier",
            "ClaimResponse.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=_identifier_sort,
            example="https://fhir-server.dev/fhir/identifier-system/claim|RESP-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        reference(
            "insurer",
            "The organization which generated this resource",
            "ClaimResponse.insurer",
            INSURER_TYPES,
            "190001",
        ),
        SearchParam(
            "outcome",
            "token",
            f"queued | complete | error | partial (system {_OUTCOME_SYSTEM})",
            "ClaimResponse.outcome",
            _enum_match(M.outcome, ClaimResponseOutcome, _OUTCOME_SYSTEM),
            lambda ctx: M.outcome.is_not(None),
            _CODE,
            sort=lambda: M.outcome,
            example="complete",
        ),
        SearchParam(
            "payment-date",
            "date",
            "The expected payment date",
            "ClaimResponse.payment.date",
            _payment_date_match,
            lambda ctx: M.payment_date_start.is_not(None),
            sort=lambda: M.payment_date_start,
            example="ge2026-02-01",
        ),
        reference(
            "patient",
            "The reference to the patient",
            "ClaimResponse.patient",
            PATIENT_TYPES,
            "10001",
        ),
        reference(
            "request",
            "The claim this answers",
            "ClaimResponse.request",
            REQUEST_TYPES,
            "170000",
        ),
        reference(
            "requestor",
            "Party responsible for the request",
            "ClaimResponse.requestor",
            REQUESTOR_TYPES,
            "Organization/190001",
        ),
        SearchParam(
            "status",
            "token",
            f"active | cancelled | draft | entered-in-error (system {_STATUS_SYSTEM})",
            "ClaimResponse.status",
            _enum_match(M.status, ClaimResponseStatus, _STATUS_SYSTEM),
            lambda ctx: M.status.is_not(None),
            _CODE,
            sort=lambda: M.status,
            example="active",
        ),
        SearchParam(
            "use",
            "token",
            f"claim | preauthorization | predetermination (system {_USE_SYSTEM})",
            "ClaimResponse.use",
            _enum_match(M.use, ClaimResponseUse, _USE_SYSTEM),
            lambda ctx: M.use.is_not(None),
            _CODE,
            sort=lambda: M.use,
            example="claim",
        ),
    ]

    return SearchRegistry(
        resource_type="ClaimResponse",
        params={p.name: p for p in params},
        # Σ elements in the R4 definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "status", "type", "use", "patient", "created", "insurer"}
            | {"request", "outcome", "total"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset(
            {"status", "type", "use", "patient", "created", "insurer", "outcome"}
        ),
        includes=tuple(
            IncludeTarget("ClaimResponse", name, t, _include_column(name, t))
            for name, targets in (
                ("patient", PATIENT_TYPES),
                ("request", REQUEST_TYPES),
                ("requestor", REQUESTOR_TYPES),
                ("insurer", INSURER_TYPES),
            )
            for t in targets
            if t in _MODELED
        ),
        # A payment notice points back at the response it pays for.
        revincludes=(
            *device_request_revincludes(
                ("insurance",), "ClaimResponse", lambda x: x.claim_response_id
            ),
            *payment_notice_revincludes(
                ("response",), "ClaimResponse", lambda x: x.claim_response_id
            ),
        ),
        default_sort=lambda: [M.claim_response_id.desc()],
    )
