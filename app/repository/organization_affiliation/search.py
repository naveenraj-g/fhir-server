"""
FHIR R4 OrganizationAffiliation search parameters
(https://www.hl7.org/fhir/R4/organizationaffiliation.html#search) plus the common `_id` /
`_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`, `_include` /
`_revinclude`, and the OpenAPI docs all come from organization_affiliation_search() below.

Each parameter's SQL reads only the search index (OrganizationAffiliationModel's columns and
child tables, see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, or_, select, true

from app.fhir.search import (
    IncludeTarget,
    MultiValueSort,
    SearchError,
    SearchParam,
    SearchRegistry,
)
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
from app.models.organization_affiliation import (
    ORGANIZATION_TYPES,
    REFERENCE_PARAMS,
    OrganizationAffiliationIdentifier,
    OrganizationAffiliationModel,
    OrganizationAffiliationReference,
    OrganizationAffiliationTelecom,
    OrganizationAffiliationToken,
)
from app.repository._search_targets import MODELED

A = OrganizationAffiliationModel
_I = OrganizationAffiliationIdentifier
_T = OrganizationAffiliationTelecom
_Tk = OrganizationAffiliationToken
_Ref = OrganizationAffiliationReference

# search parameter -> (column prefix, target types) of a reference held on the row
_COLUMNS = {
    "primary-organization": ("organization", ORGANIZATION_TYPES),
    "participating-organization": ("participating_organization", ORGANIZATION_TYPES),
}
# search parameter -> target types of a reference held in OrganizationAffiliationReference
_TABLE = {
    param: (resource_type,) for param, (_e, resource_type) in REFERENCE_PARAMS.items()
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
    return exists(select(literal(1)).where(model.affiliation_pk == A.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.affiliation_pk == A.id, *conditions)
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
    return A.organization_affiliation_id == int(token.code)


def _active_match(value, modifier, ctx):
    token = parse_token(value)
    if token.code not in ("true", "false") or token.system:  # boolean: no code system
        raise SearchError(value, f"'active' takes true or false, not '{value}'.")
    return A.active.is_(token.code == "true")


def _period_match(value, modifier, ctx):
    return period_match(A.period_start, A.period_end, value)


# -- identifier, tokens and telecom --------------------------------------------------------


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


def _telecom_match(system: str | None):
    """R4 token search on a ContactPoint: `code` matches `value`, the optional `system|` part
    matches `use`. `phone` / `email` also require ContactPoint.system to be that kind."""

    def match(value, modifier, ctx):
        condition = token_condition(_T.use, _T.value, parse_token(value))
        return (
            _exists(_T, condition, _T.system == system)
            if system
            else _exists(_T, condition)
        )

    return match


def _telecom_present(system: str | None):
    def present(ctx):
        return _exists(_T, _T.system == system) if system else _exists(_T)

    return present


# -- references ----------------------------------------------------------------------------


def _column_ref(prefix: str, targets: tuple[str, ...]):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the row."""
    ref, type_, id_ = (
        getattr(A, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(A, f"{prefix}_identifier_system"),
        getattr(A, f"{prefix}_identifier_value"),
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


def _table_ref(param: str, targets: tuple[str, ...]):
    """(match, present, chain, sort) for a Reference held in OrganizationAffiliationReference
    rows, selected by `param`."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return _exists(
                _Ref,
                _Ref.param == param,
                token_condition(
                    _Ref.reference_identifier_system,
                    _Ref.reference_identifier_value,
                    parse_token(value),
                ),
            )
        return _exists(
            _Ref,
            _Ref.param == param,
            reference_match(
                _Ref.reference_type,
                _Ref.reference_id,
                _Ref.reference_reference,
                value,
                modifier,
                ctx,
                targets,
                str,
            ),
        )

    def present(ctx):
        return _exists(
            _Ref,
            _Ref.param == param,
            or_(
                _Ref.reference_reference.is_not(None),
                _Ref.reference_identifier_value.is_not(None),
            ),
        )

    def chain(target, inner, ctx):
        return _exists(
            _Ref,
            _Ref.param == param,
            _Ref.reference_type == target,
            _Ref.reference_id.in_(_referenced(target, inner, ctx)),
        )

    def sort():
        return _child_sort(_Ref.reference_id, _Ref, _Ref.param == param)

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
        ids = select(_Ref.reference_id).where(
            _Ref.affiliation_pk.in_({i.id for i in items}),
            _Ref.param == param,
            _Ref.reference_type == resource_type,
            _Ref.reference_id.is_not(None),
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars().all()),
        )

    return fetch


def revinclude_organization_affiliations(param: str, resource_type: str, key):
    """_revinclude=OrganizationAffiliation:<param>."""

    async def fetch(session, ctx, rows):
        ids = {key(r) for r in rows}
        if param in _COLUMNS:
            prefix = _COLUMNS[param][0]
            condition = and_(
                getattr(A, f"{prefix}_type") == resource_type,
                getattr(A, f"{prefix}_id").in_(ids),
            )
        else:
            condition = A.id.in_(
                select(_Ref.affiliation_pk).where(
                    _Ref.param == param,
                    _Ref.reference_type == resource_type,
                    _Ref.reference_id.in_(ids),
                )
            )
        return await _fetch(
            session, select(A).where(A.tenant_id == ctx.tenant_id, condition)
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders OrganizationAffiliation rows."""
    from app.fhir.mappers.organization_affiliation import (
        to_fhir_organization_affiliation,
    )
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "OrganizationAffiliation",
            lambda a: a.organization_affiliation_id,
            to_fhir_organization_affiliation,
            "organization-affiliations",
        )
    )


# -- registry ------------------------------------------------------------------------------

_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_IDENTIFIER = frozenset({"text", "not", "of-type", "missing"})
_TELECOM = frozenset({"not", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
_IDENTIFIER_TEXT_DOC = {
    "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
}

# reference parameter -> (description, example)
_REFERENCE_DOCS = {
    "endpoint": (
        "Technical endpoints providing access to services operated for this role",
        "620000",
    ),
    "location": ("The location(s) at which the role occurs", "230000"),
    "network": (
        "Health insurance provider network in which the participatingOrganization provides the role's services",
        "190000",
    ),
    "participating-organization": (
        "The organization that provides services to the primary organization",
        "190000",
    ),
    "primary-organization": (
        "The organization that receives the services from the participating organization",
        "190000",
    ),
    "service": ("Healthcare services provided through the role", "150000"),
}


@cache
def organization_affiliation_search() -> SearchRegistry:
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

    expressions = {
        "endpoint": "OrganizationAffiliation.endpoint",
        "location": "OrganizationAffiliation.location",
        "network": "OrganizationAffiliation.network",
        "participating-organization": "OrganizationAffiliation.participatingOrganization",
        "primary-organization": "OrganizationAffiliation.organization",
        "service": "OrganizationAffiliation.healthcareService",
    }
    references = {
        **{name: _column_ref(prefix, t) for name, (prefix, t) in _COLUMNS.items()},
        **{name: _table_ref(name, t) for name, t in _TABLE.items()},
    }
    targets = {**{n: t for n, (_p, t) in _COLUMNS.items()}, **_TABLE}

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public organization affiliation id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: A.organization_affiliation_id,
            example="870000",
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
            "active",
            "token",
            "Whether this organization affiliation record is in active use",
            "OrganizationAffiliation.active",
            _active_match,
            lambda ctx: A.active.is_not(None),
            frozenset({"not", "missing"}),
            sort=lambda: A.active,
            example="true",
            modifier_docs={
                "not": "`:not` — active is not this value, or is not recorded at all."
            },
        ),
        SearchParam(
            "date",
            "date",
            "The period during which the participatingOrganization is affiliated with the "
            "primary organization",
            "OrganizationAffiliation.period",
            _period_match,
            lambda ctx: or_(A.period_start.is_not(None), A.period_end.is_not(None)),
            sort=lambda: A.period_start,
            example="ge2026-01-01",
        ),
        SearchParam(
            "email",
            "token",
            "A value in an email contact (ContactPoint.value where system = email)",
            "OrganizationAffiliation.telecom.where(system='email')",
            _telecom_match("email"),
            _telecom_present("email"),
            _TELECOM,
            example="contact@fhir-server.dev",
        ),
        SearchParam(
            "identifier",
            "token",
            "An organization affiliation's Identifier",
            "OrganizationAffiliation.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/organization-affiliation|OA-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        SearchParam(
            "phone",
            "token",
            "A value in a phone contact (ContactPoint.value where system = phone)",
            "OrganizationAffiliation.telecom.where(system='phone')",
            _telecom_match("phone"),
            _telecom_present("phone"),
            _TELECOM,
            example="555-9988",
        ),
        token(
            "role",
            "Definition of the role the participatingOrganization plays",
            "OrganizationAffiliation.code",
            "http://terminology.hl7.org/CodeSystem/organization-role|provider",
        ),
        token(
            "specialty",
            "Specific specialty of the participatingOrganization in the context of the role",
            "OrganizationAffiliation.specialty",
            "http://snomed.info/sct|394802001",
        ),
        SearchParam(
            "telecom",
            "token",
            "The value in any kind of contact (ContactPoint.value; `use|value` also matches the use)",
            "OrganizationAffiliation.telecom",
            _telecom_match(None),
            _telecom_present(None),
            _TELECOM,
            example="555-9988",
        ),
        *(
            reference(name, expressions[name], references[name], targets[name])
            for name in _REFERENCE_DOCS
        ),
    ]

    return SearchRegistry(
        resource_type="OrganizationAffiliation",
        params={p.name: p for p in params},
        # Σ elements in the R4 OrganizationAffiliation definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {
                "identifier",
                "active",
                "period",
                "organization",
                "participatingOrganization",
            }
            | {"network", "code", "specialty", "location", "telecom"}
        ),
        # R4 requires no OrganizationAffiliation element.
        mandatory_elements=frozenset(),
        includes=(
            *(
                IncludeTarget(
                    "OrganizationAffiliation", name, t, _include_column(prefix, t)
                )
                for name, (prefix, targets_) in _COLUMNS.items()
                for t in targets_
                if t in _MODELED
            ),
            *(
                IncludeTarget(
                    "OrganizationAffiliation", name, t, _include_table(name, t)
                )
                for name, targets_ in _TABLE.items()
                for t in targets_
                if t in _MODELED
            ),
        ),
        # Nothing points at an OrganizationAffiliation through an R4 search parameter.
        revincludes=(),
        default_sort=lambda: [A.organization_affiliation_id.desc()],
    )
