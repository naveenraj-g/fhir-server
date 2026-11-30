"""
FHIR R4 Account search parameters (https://www.hl7.org/fhir/R4/account.html#search) plus the
common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from account_search() below. Same
arrangement as app.repository.coverage.search.

Each parameter's SQL reads only the search index (AccountModel's columns and child tables, see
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
    period_match,
    reference_match,
    string_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.account import (
    OWNER_TYPES,
    SUBJECT_TYPES,
    AccountIdentifier,
    AccountModel,
    AccountStatus,
    AccountSubject,
    AccountToken,
)
from app.repository._charge_item_revinclude import charge_item_revincludes
from app.repository._encounter_revinclude import reference_encounter_revincludes
from app.repository._invoice_revinclude import invoice_revincludes
from app.repository._search_targets import MODELED

A = AccountModel
_I = AccountIdentifier
_Tk = AccountToken
_S = AccountSubject
_STATUS_SYSTEM = "http://hl7.org/fhir/account-status"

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
    return exists(select(literal(1)).where(model.account_pk == A.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.account_pk == A.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(A.updated_at, A.created_at)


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
    return A.account_id == int(token.code)


def _status_match(value, modifier, ctx):
    """A `code` with a required binding: `code` or `system|code`; another system or `|code` (no
    system) never matches; an unknown code matches nothing (rather than failing the Postgres
    enum cast)."""
    token = parse_token(value)
    if token.system is not None and token.system != _STATUS_SYSTEM:
        return false()
    if token.code is None:
        return A.status.is_not(None)
    try:
        return A.status == AccountStatus(token.code)
    except ValueError:
        return false()


def _name_match(value, modifier, ctx):
    return string_match(A.name, A.name_norm, value, modifier)


def _period_match(value, modifier, ctx):
    return period_match(A.service_period_start, A.service_period_end, value)


# -- identifier and type --------------------------------------------------------------------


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


def _type_match(value, modifier, ctx):
    return _exists(
        _Tk,
        _Tk.param == "type",
        coded_token_match(
            _Tk.system, _Tk.code, value, modifier, (_Tk.text_norm, _Tk.display_norm)
        ),
    )


# -- references ----------------------------------------------------------------------------


def _subject_reference(targets: tuple[str, ...], *filters):
    """(match, present, chain, sort) for `subject`, held in AccountSubject rows; `filters`
    narrows it (`patient` is the rows that name a Patient)."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return _exists(
                _S,
                *filters,
                token_condition(
                    _S.reference_identifier_system,
                    _S.reference_identifier_value,
                    parse_token(value),
                ),
            )
        return _exists(
            _S,
            *filters,
            reference_match(
                _S.reference_type,
                _S.reference_id,
                _S.reference_reference,
                value,
                modifier,
                ctx,
                targets,
                str,
            ),
        )

    def present(ctx):
        return _exists(
            _S,
            *filters,
            or_(
                _S.reference_reference.is_not(None),
                _S.reference_identifier_value.is_not(None),
            ),
        )

    def chain(target, inner, ctx):
        return _exists(
            _S,
            *filters,
            _S.reference_type == target,
            _S.reference_id.in_(_referenced(target, inner, ctx)),
        )

    def sort():
        return _child_sort(_S.reference_id, _S, *filters)

    return match, present, chain, sort


def _owner_reference():
    """(match, present, chain, sort) for `owner`, held as `owner_*` columns."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return token_condition(
                A.owner_identifier_system,
                A.owner_identifier_value,
                parse_token(value),
            )
        return reference_match(
            A.owner_type,
            A.owner_id,
            A.owner_reference,
            value,
            modifier,
            ctx,
            OWNER_TYPES,
            str,
        )

    def present(ctx):
        return or_(
            A.owner_reference.is_not(None), A.owner_identifier_value.is_not(None)
        )

    def chain(target, inner, ctx):
        return and_(
            A.owner_type == target, A.owner_id.in_(_referenced(target, inner, ctx))
        )

    return match, present, chain, lambda: A.owner_id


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


def _include_subject(resource_type: str):
    async def fetch(session, ctx, accounts):
        ids = select(_S.reference_id).where(
            _S.account_pk.in_({a.id for a in accounts}),
            _S.reference_type == resource_type,
            _S.reference_id.is_not(None),
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars().all()),
        )

    return fetch


def _include_owner(resource_type: str):
    async def fetch(session, ctx, accounts):
        ids = {
            a.owner_id for a in accounts if a.owner_type == resource_type and a.owner_id
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def revinclude_accounts(param: str, resource_type: str, key):
    """_revinclude=Account:subject / :patient / :owner."""

    async def fetch(session, ctx, rows):
        ids = {key(r) for r in rows}
        if param == "owner":
            condition = and_(A.owner_type == resource_type, A.owner_id.in_(ids))
        else:
            condition = A.id.in_(
                select(_S.account_pk).where(
                    _S.reference_type == resource_type, _S.reference_id.in_(ids)
                )
            )
        return await _fetch(
            session, select(A).where(A.tenant_id == ctx.tenant_id, condition)
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders Account rows."""
    from app.fhir.mappers.account import to_fhir_account
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind("Account", lambda a: a.account_id, to_fhir_account, "accounts")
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
def account_search() -> SearchRegistry:
    _register_kind()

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
            "Logical id of the resource (the public account id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: A.account_id,
            example="690000",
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
            "identifier",
            "token",
            "Account number",
            "Account.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/account|ACC-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        SearchParam(
            "name",
            "string",
            "Human-readable label",
            "Account.name",
            _name_match,
            lambda ctx: A.name.is_not(None),
            _STRING,
            sort=lambda: A.name_norm,
            example="Inpatient account",
        ),
        reference(
            "owner",
            "Entity managing the Account",
            "Account.owner",
            _owner_reference(),
            OWNER_TYPES,
            "190001",
        ),
        reference(
            "patient",
            "The entity that caused the expenses, when it is a patient",
            "Account.subject.where(resolve() is Patient)",
            _subject_reference(("Patient",), _S.reference_type == "Patient"),
            ("Patient",),
            "10001",
        ),
        SearchParam(
            "period",
            "date",
            "Transaction window",
            "Account.servicePeriod",
            _period_match,
            lambda ctx: or_(
                A.service_period_start.is_not(None),
                A.service_period_end.is_not(None),
            ),
            sort=lambda: A.service_period_start,
            example="ge2026-01-01",
        ),
        SearchParam(
            "status",
            "token",
            "active | inactive | entered-in-error | on-hold | unknown "
            f"(system {_STATUS_SYSTEM})",
            "Account.status",
            _status_match,
            lambda ctx: A.status.is_not(None),
            _CODE,
            sort=lambda: A.status,
            example="active",
        ),
        reference(
            "subject",
            "The entity that caused the expenses",
            "Account.subject",
            _subject_reference(SUBJECT_TYPES),
            SUBJECT_TYPES,
            "Patient/10001",
        ),
        SearchParam(
            "type",
            "token",
            "E.g. patient, expense, depreciation",
            "Account.type",
            _type_match,
            lambda ctx: _exists(_Tk, _Tk.param == "type"),
            _TOKEN,
            sort=lambda: _child_sort(_Tk.code, _Tk, _Tk.param == "type"),
            example="http://terminology.hl7.org/CodeSystem/v3-ActCode|PBILLACCT",
        ),
    ]

    return SearchRegistry(
        resource_type="Account",
        params={p.name: p for p in params},
        # Σ elements in the R4 Account definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "status", "type", "name", "subject", "servicePeriod"}
            | {"coverage", "owner"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"status"}),
        includes=(
            *(
                IncludeTarget("Account", name, t, _include_subject(t))
                for name, targets in (
                    ("patient", ("Patient",)),
                    ("subject", SUBJECT_TYPES),
                )
                for t in targets
                if t in _MODELED
            ),
            *(
                IncludeTarget("Account", "owner", t, _include_owner(t))
                for t in OWNER_TYPES
                if t in _MODELED
            ),
        ),
        # An Encounter names the accounts it is billed to.
        revincludes=(
            *invoice_revincludes(("account",), "Account", lambda x: x.account_id),
            *charge_item_revincludes(("account",), "Account", lambda x: x.account_id),
            *reference_encounter_revincludes(
                "Account", lambda a: a.account_id, params=("account",)
            ),
        ),
        default_sort=lambda: [A.account_id.desc()],
    )
