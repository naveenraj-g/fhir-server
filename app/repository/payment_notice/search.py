"""
FHIR R4 PaymentNotice search parameters (https://www.hl7.org/fhir/R4/paymentnotice.html#search)
plus the common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from payment_notice_search() below.
Same arrangement as app.repository.payment_notice.search; `request` and `response`
are Reference(Any).

Each parameter's SQL reads only the search index (the model's columns and child tables) - never
`content`.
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
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.payment_notice import (
    PROVIDER_TYPES,
    REQUEST_TYPES,
    RESPONSE_TYPES,
    PaymentNoticeIdentifier,
    PaymentNoticeModel,
    PaymentNoticePaymentStatus,
    PaymentNoticeStatus,
)
from app.repository._search_targets import MODELED

M = PaymentNoticeModel
_I = PaymentNoticeIdentifier
_P = PaymentNoticePaymentStatus
_STATUS_SYSTEM = "http://hl7.org/fhir/fm-status"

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
    return exists(select(literal(1)).where(_I.payment_notice_pk == M.id, *conditions))


def _exists_payment_status(*conditions):
    """Correlated EXISTS against the paymentStatus index table."""
    return exists(select(literal(1)).where(_P.payment_notice_pk == M.id, *conditions))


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
    return M.payment_notice_id == int(token.code)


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
            select(fn(_I.value)).where(_I.payment_notice_pk == M.id).scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


# -- payment status ------------------------------------------------------------------------


def _payment_status_match(value, modifier, ctx):
    return _exists_payment_status(
        coded_token_match(
            _P.system, _P.code, value, modifier, (_P.text_norm, _P.display_norm)
        )
    )


def _payment_status_sort():
    """Several codings per concept: the smallest ascending, the largest descending."""

    def agg(fn):
        return select(fn(_P.code)).where(_P.payment_notice_pk == M.id).scalar_subquery()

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


def revinclude_payment_notices(param: str, resource_type: str, key):
    """_revinclude=PaymentNotice:request / :response / :provider (each parameter is the column
    prefix of its reference)."""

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
    from app.fhir.mappers.payment_notice import (
        to_fhir_payment_notice,
    )
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "PaymentNotice",
            lambda row: row.payment_notice_id,
            to_fhir_payment_notice,
            "payment-notices",
        )
    )


# -- registry ------------------------------------------------------------------------------

_IDENTIFIER = frozenset({"text", "not", "of-type", "missing"})
_CODE = frozenset({"not", "missing"})
_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
_IDENTIFIER_TEXT_DOC = {
    "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
}


@cache
def payment_notice_search() -> SearchRegistry:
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
            "Logical id of the resource (the public payment notice id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: M.payment_notice_id,
            example="730000",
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
            "Creation date for the notice",
            "PaymentNotice.created",
            _created_match,
            lambda ctx: M.created_start.is_not(None),
            sort=lambda: M.created_start,
            example="ge2026-01-01",
        ),
        SearchParam(
            "identifier",
            "token",
            "The business identifier of the notice",
            "PaymentNotice.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=_identifier_sort,
            example="https://fhir-server.dev/fhir/identifier-system/payment-notice|PAY-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        SearchParam(
            "payment-status",
            "token",
            "The status of the payment (e.g. paid, cleared)",
            "PaymentNotice.paymentStatus",
            _payment_status_match,
            lambda ctx: _exists_payment_status(),
            _TOKEN,
            sort=_payment_status_sort,
            example="http://terminology.hl7.org/CodeSystem/paymentstatus|paid",
        ),
        reference(
            "provider",
            "The reference to the provider",
            "PaymentNotice.provider",
            PROVIDER_TYPES,
            "Organization/190001",
        ),
        reference(
            "request",
            "The claim or other resource this payment is for",
            "PaymentNotice.request",
            REQUEST_TYPES,
            "Claim/170000",
        ),
        reference(
            "response",
            "The response to that resource",
            "PaymentNotice.response",
            RESPONSE_TYPES,
            "ClaimResponse/180000",
        ),
        SearchParam(
            "status",
            "token",
            f"active | cancelled | draft | entered-in-error (system {_STATUS_SYSTEM})",
            "PaymentNotice.status",
            _enum_match(M.status, PaymentNoticeStatus, _STATUS_SYSTEM),
            lambda ctx: M.status.is_not(None),
            _CODE,
            sort=lambda: M.status,
            example="active",
        ),
    ]

    return SearchRegistry(
        resource_type="PaymentNotice",
        params={p.name: p for p in params},
        # Σ elements in the R4 definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "status", "request", "response", "created", "provider"}
            | {
                "payment",
                "paymentDate",
                "payee",
                "recipient",
                "amount",
                "paymentStatus",
            }
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset(
            {"status", "created", "payment", "recipient", "amount"}
        ),
        includes=tuple(
            IncludeTarget("PaymentNotice", name, t, _include_column(name, t))
            for name, targets in (
                ("request", REQUEST_TYPES),
                ("response", RESPONSE_TYPES),
                ("provider", PROVIDER_TYPES),
            )
            for t in targets
            if t in _MODELED
        ),
        # Nothing but `Provenance:target` (added to every registry) points back here.
        revincludes=(),
        default_sort=lambda: [M.payment_notice_id.desc()],
    )
