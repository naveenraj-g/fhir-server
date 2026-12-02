"""
FHIR R4 Contract search parameters (https://www.hl7.org/fhir/R4/contract.html#search) plus the
common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from contract_search() below. Same
arrangement as app.repository.document_manifest.search (shared identifier and reference tables,
Reference(Any)).

Each parameter's SQL reads only the search index (ContractModel's columns and child tables, see
its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import exists, false, func, literal, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import (
    date_match,
    period_match,
    reference_match,
    token_condition,
    token_match,
    token_text_match,
    uri_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.contract import (
    AUTHORITY_TYPES,
    DOMAIN_TYPES,
    SIGNER_TYPES,
    SUBJECT_TYPES,
    ContractIdentifier,
    ContractModel,
    ContractReference,
    ContractStatus,
)
from app.repository._search_targets import MODELED

C = ContractModel
_I = ContractIdentifier
_R = ContractReference
_STATUS_SYSTEM = "http://hl7.org/fhir/contract-status"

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
    return exists(select(literal(1)).where(model.contract_pk == C.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.contract_pk == C.id, *conditions)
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
    return C.contract_id == int(token.code)


def _status_match(value, modifier, ctx):
    """`status`, a `code` with a required binding: `code` or `system|code`; another system or
    `|code` (no system) never matches; an unknown code matches nothing (rather than failing the
    Postgres enum cast)."""
    token = parse_token(value)
    if token.system is not None and token.system != _STATUS_SYSTEM:
        return false()
    if token.code is None:
        return C.status.is_not(None)
    try:
        return C.status == ContractStatus(token.code)
    except ValueError:
        return false()


def _issued_match(value, modifier, ctx):
    return period_match(C.issued_start, C.issued_end, value)


# -- identifier ----------------------------------------------------------------------------


def _identifier_like():
    """(match, present, sort) for the identifier rows."""

    def match(value, modifier, ctx):
        if modifier == "text":
            return _exists(
                _I, token_text_match((_I.type_text_norm, _I.type_display_norm), value)
            )
        if modifier == "of-type":
            wanted_system, wanted_code, wanted = parse_of_type(value)
            return _exists(
                _I,
                _I.type_system == wanted_system,
                _I.type_code == wanted_code,
                _I.value == wanted,
            )
        return _exists(_I, token_match(_I.system, _I.value, value))

    def present(ctx):
        return _exists(_I, or_(_I.value.is_not(None), _I.system.is_not(None)))

    return match, present, lambda: _child_sort(_I.value, _I)


# -- references ----------------------------------------------------------------------------


def _child_reference(targets: tuple[str, ...], *filters):
    """(match, present, chain, sort) for a Reference held in ContractReference rows
    (`reference_*` columns) selected by `filters`."""
    model = _R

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


def _include_child(resource_type: str, *filters):
    async def fetch(session, ctx, contracts):
        ids = select(_R.reference_id).where(
            _R.contract_pk.in_({c.id for c in contracts}),
            _R.reference_type == resource_type,
            _R.reference_id.is_not(None),
            *filters,
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars().all()),
        )

    return fetch


def revinclude_contracts_via_reference(param: str, resource_type: str, key):
    """_revinclude=Contract:subject / :patient / :authority / :domain / :signer. `patient` reads
    the `subject` rows."""
    row_param = "subject" if param == "patient" else param

    async def fetch(session, ctx, rows):
        pks = select(_R.contract_pk).where(
            _R.param == row_param,
            _R.reference_type == resource_type,
            _R.reference_id.in_({key(r) for r in rows}),
        )
        return await _fetch(
            session, select(C).where(C.tenant_id == ctx.tenant_id, C.id.in_(pks))
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders Contract rows."""
    from app.fhir.mappers.contract import to_fhir_contract
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "Contract",
            lambda c: c.contract_id,
            to_fhir_contract,
            "contracts",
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
_URI_DOC = {
    "below": "`:below` — stored URLs that start with the value.",
    "above": "`:above` — stored URLs that are a prefix of the value.",
}
_URI = frozenset({"above", "below", "missing"})


@cache
def contract_search() -> SearchRegistry:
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

    def table(param, targets, *extra):
        return _child_reference(targets, _R.param == param, *extra)

    def uri(name, description, expression, column, example):
        return SearchParam(
            name,
            "uri",
            description,
            expression,
            lambda v, m, ctx: uri_match(column, v, m),
            lambda ctx: column.is_not(None),
            _URI,
            sort=lambda: column,
            example=example,
            modifier_docs=_URI_DOC,
        )

    identifier_match, identifier_present, identifier_sort = _identifier_like()

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public contract id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.contract_id,
            example="940000",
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
            "authority",
            "The authority of the contract",
            "Contract.authority",
            table("authority", AUTHORITY_TYPES),
            AUTHORITY_TYPES,
            "Organization/190000",
        ),
        reference(
            "domain",
            "The domain of the contract",
            "Contract.domain",
            table("domain", DOMAIN_TYPES),
            DOMAIN_TYPES,
            "Location/230000",
        ),
        SearchParam(
            "identifier",
            "token",
            "The identity of the contract",
            "Contract.identifier",
            identifier_match,
            identifier_present,
            _IDENTIFIER,
            sort=identifier_sort,
            example="https://fhir-server.dev/fhir/identifier-system/contract|C-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        uri(
            "instantiates",
            "A source definition of the contract",
            "Contract.instantiatesUri",
            C.instantiates_uri,
            "https://fhir-server.dev/contract-definition",
        ),
        SearchParam(
            "issued",
            "date",
            "The date/time the contract was issued",
            "Contract.issued",
            _issued_match,
            lambda ctx: C.issued_start.is_not(None),
            sort=lambda: C.issued_start,
            example="ge2026-01-01",
        ),
        reference(
            "patient",
            "The identity of the subject of the contract (if a patient)",
            "Contract.subject.where(resolve() is Patient)",
            table("subject", ("Patient",), _R.reference_type == "Patient"),
            ("Patient",),
            "10001",
        ),
        reference(
            "signer",
            "Contract Signatory Party",
            "Contract.signer.party",
            table("signer", SIGNER_TYPES),
            SIGNER_TYPES,
            "Patient/10001",
        ),
        SearchParam(
            "status",
            "token",
            f"amended | appended | cancelled | disputed | entered-in-error | executable | "
            f"executed | negotiable | offered | policy | rejected | renewed | revoked | "
            f"resolved | terminated (system {_STATUS_SYSTEM})",
            "Contract.status",
            _status_match,
            lambda ctx: C.status.is_not(None),
            _CODE,
            sort=lambda: C.status,
            example="executable",
        ),
        reference(
            "subject",
            "The identity of the subject of the contract",
            "Contract.subject",
            table("subject", SUBJECT_TYPES),
            SUBJECT_TYPES,
            "Patient/10001",
        ),
        uri(
            "url",
            "The basal contract definition",
            "Contract.url",
            C.url,
            "https://fhir-server.dev/contract/standard",
        ),
    ]

    def table_includes(name, targets, row_param=None, *extra):
        return tuple(
            IncludeTarget(
                "Contract",
                name,
                t,
                _include_child(t, _R.param == (row_param or name), *extra),
            )
            for t in targets
            if t in _MODELED
        )

    return SearchRegistry(
        resource_type="Contract",
        params={p.name: p for p in params},
        # Σ elements in the R4 Contract definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {
                "identifier",
                "url",
                "version",
                "status",
                "legalState",
                "instantiatesCanonical",
                "instantiatesUri",
                "issued",
                "applies",
                "subject",
                "authority",
                "domain",
                "site",
                "name",
                "title",
                "subtitle",
                "alias",
                "scope",
                "topic[x]",
                "type",
                "subType",
            }
        ),
        # R4 has no element with minimum cardinality 1 on Contract itself.
        mandatory_elements=frozenset(),
        includes=(
            *table_includes(
                "patient", ("Patient",), "subject", _R.reference_type == "Patient"
            ),
            *table_includes("subject", SUBJECT_TYPES),
            *table_includes("authority", AUTHORITY_TYPES),
            *table_includes("domain", DOMAIN_TYPES),
            *table_includes("signer", SIGNER_TYPES),
        ),
        # Nothing points at a Contract through an R4 search parameter of another resource that
        # is declared here.
        revincludes=(),
        default_sort=lambda: [C.contract_id.desc()],
    )
