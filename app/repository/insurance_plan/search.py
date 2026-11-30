"""
FHIR R4 InsurancePlan search parameters (https://www.hl7.org/fhir/R4/insuranceplan.html#search)
plus the common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL,
`_sort`, `_include` / `_revinclude`, and the OpenAPI docs all come from insurance_plan_search()
below. The name, address and type matching work as on Organization.

Each parameter's SQL reads only the search index (InsurancePlanModel's columns and child tables,
see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import (
    ArrayAggregate,
    array_string_match,
    coded_token_match,
    date_match,
    earliest,
    reference_match,
    string_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.insurance_plan import (
    ENDPOINT_TYPES,
    ORGANIZATION_TYPES,
    InsurancePlanAddress,
    InsurancePlanEndpoint,
    InsurancePlanIdentifier,
    InsurancePlanModel,
    InsurancePlanStatus,
    InsurancePlanType,
)
from app.repository._search_targets import MODELED
from app.schemas.enums import AddressUse

C = InsurancePlanModel
_I = InsurancePlanIdentifier
_T = InsurancePlanType
_STATUS_SYSTEM = "http://hl7.org/fhir/publication-status"
_ADDRESS_USE_SYSTEM = "http://hl7.org/fhir/address-use"
# search parameter -> (column prefix, element) of a reference held on the row
_COLUMNS = {
    "owned-by": ("owned_by", "ownedBy"),
    "administered-by": ("administered_by", "administeredBy"),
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
        select(literal(1)).where(model.insurance_plan_pk == C.id, *conditions)
    )


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.insurance_plan_pk == C.id, *conditions)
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
    return C.insurance_plan_id == int(token.code)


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


def _address_use_match(value, modifier, ctx):
    token = parse_token(value)
    if token.system is not None and token.system != _ADDRESS_USE_SYSTEM:
        return false()  # another system, or `|code` (no system) — address-use is always coded in its own
    if token.code is None:
        return _exists(InsurancePlanAddress, InsurancePlanAddress.use.is_not(None))
    try:
        use = AddressUse(token.code)
    except ValueError:
        return false()
    return _exists(InsurancePlanAddress, InsurancePlanAddress.use == use)


# -- strings -------------------------------------------------------------------------------


def _name_sort():
    """_sort key for `name`, whose expression is `name | alias`: the name or
    any alias, whichever comes first in the requested order."""
    return MultiValueSort(
        ascending=earliest(
            C.name_norm, ArrayAggregate(C.alias_norm, "min"), descending=False
        ),
        descending=earliest(
            C.name_norm, ArrayAggregate(C.alias_norm, "max"), descending=True
        ),
    )


def _name_match(value, modifier, ctx):
    return or_(
        string_match(C.name, C.name_norm, value, modifier),
        array_string_match(C.alias, C.alias_norm, value, modifier),
    )


def _phonetic_match(value, modifier, ctx):
    from app.core.phonetic import phonetic_codes

    codes = phonetic_codes(value)
    if not codes:
        return false()
    # Every word of the query must sound like some word of the name.
    return and_(*(C.name_phonetic.like(f"% {code} %") for code in codes))


_A = InsurancePlanAddress
_ADDRESS_PARTS = {
    "text": (_A.text, _A.text_norm),
    "city": (_A.city, _A.city_norm),
    "district": (_A.district, _A.district_norm),
    "state": (_A.state, _A.state_norm),
    "postal_code": (_A.postal_code, _A.postal_code_norm),
    "country": (_A.country, _A.country_norm),
}


def _address_match(value, modifier, ctx):
    # R4: "may match any of the string fields in the Address, including
    # line, city, district, state, country, postalCode, and/or text".
    return _exists(
        _A,
        or_(
            array_string_match(_A.line, _A.line_norm, value, modifier),
            *(
                string_match(raw, norm, value, modifier)
                for raw, norm in _ADDRESS_PARTS.values()
            ),
        ),
    )


def _address_part(part):
    raw, norm = _ADDRESS_PARTS[part]

    def match(value, modifier, ctx):
        return _exists(_A, string_match(raw, norm, value, modifier))

    def present(ctx):
        return _exists(_A, raw.is_not(None))

    return match, present


# -- identifier and type -------------------------------------------------------------------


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
        _T,
        coded_token_match(
            _T.system, _T.code, value, modifier, (_T.text_norm, _T.display_norm)
        ),
    )


# -- references ----------------------------------------------------------------------------


def _column_ref(prefix: str, targets: tuple[str, ...]):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the row."""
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


_E = InsurancePlanEndpoint


def _endpoint_match(value, modifier, ctx):
    if modifier == "identifier":
        return _exists(
            _E,
            token_condition(
                _E.reference_identifier_system,
                _E.reference_identifier_value,
                parse_token(value),
            ),
        )
    return _exists(
        _E,
        reference_match(
            _E.reference_type,
            _E.reference_id,
            _E.reference_reference,
            value,
            modifier,
            ctx,
            ("Endpoint",),
            str,
        ),
    )


def _endpoint_chain(target, inner, ctx):
    return _exists(
        _E,
        _E.reference_type == target,
        _E.reference_id.in_(_referenced(target, inner, ctx)),
    )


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
    async def fetch(session, ctx, plans):
        type_, id_ = f"{prefix}_type", f"{prefix}_id"
        ids = {
            getattr(c, id_)
            for c in plans
            if getattr(c, type_) == resource_type and getattr(c, id_)
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def _include_endpoint(resource_type: str):
    async def fetch(session, ctx, plans):
        ids = select(_E.reference_id).where(
            _E.insurance_plan_pk.in_({p.id for p in plans}),
            _E.reference_type == resource_type,
            _E.reference_id.is_not(None),
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars().all()),
        )

    return fetch


def revinclude_insurance_plans(param: str, resource_type: str, key):
    """_revinclude=InsurancePlan:owned-by | :administered-by | :endpoint."""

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
                select(_E.insurance_plan_pk).where(
                    _E.reference_type == resource_type, _E.reference_id.in_(ids)
                )
            )
        return await _fetch(
            session, select(C).where(C.tenant_id == ctx.tenant_id, condition)
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders InsurancePlan rows."""
    from app.fhir.mappers.insurance_plan import to_fhir_insurance_plan
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "InsurancePlan",
            lambda p: p.insurance_plan_id,
            to_fhir_insurance_plan,
            "insurance-plans",
        )
    )


# -- registry ------------------------------------------------------------------------------

_STRING = frozenset({"exact", "contains", "missing"})
_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_IDENTIFIER = frozenset({"text", "not", "of-type", "missing"})
_CODE = frozenset({"not", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
_IDENTIFIER_TEXT_DOC = {
    "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
}


@cache
def insurance_plan_search() -> SearchRegistry:
    _register_kind()

    def reference(
        name, description, expression, parts, targets, example
    ) -> SearchParam:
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

    def address_part(name, part, element, description, example):
        match, present = _address_part(part)
        column = _ADDRESS_PARTS[part][1]
        return SearchParam(
            name,
            "string",
            description,
            f"InsurancePlan.contact.address.{element}",
            match,
            present,
            _STRING,
            sort=lambda column=column: _child_sort(column, _A),
            example=example,
        )

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public insurance plan id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.insurance_plan_id,
            example="360000",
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
            "address",
            "string",
            "A server defined search that may match any of the string fields in the Address, "
            "including line, city, district, state, country, postalCode, and/or text",
            "InsurancePlan.contact.address",
            _address_match,
            lambda ctx: _exists(_A),
            _STRING,
            example="Main St",
        ),
        address_part(
            "address-city",
            "city",
            "city",
            "A city specified in an address",
            "Chennai",
        ),
        address_part(
            "address-country",
            "country",
            "country",
            "A country specified in an address",
            "IN",
        ),
        address_part(
            "address-postalcode",
            "postal_code",
            "postalCode",
            "A postal code specified in an address",
            "600001",
        ),
        address_part(
            "address-state",
            "state",
            "state",
            "A state specified in an address",
            "TN",
        ),
        SearchParam(
            "address-use",
            "token",
            "A use code specified in an address (home | work | temp | old | billing; system "
            f"{_ADDRESS_USE_SYSTEM})",
            "InsurancePlan.contact.address.use",
            _address_use_match,
            lambda ctx: _exists(_A, _A.use.is_not(None)),
            _CODE,
            example="work",
        ),
        SearchParam(
            "identifier",
            "token",
            "Any identifier of the insurance plan",
            "InsurancePlan.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/insurance-plan|PLAN-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        SearchParam(
            "name",
            "string",
            "A portion of the plan's name or alias",
            "InsurancePlan.name | InsurancePlan.alias",
            _name_match,
            lambda ctx: or_(C.name.is_not(None), C.alias.is_not(None)),
            _STRING,
            sort=_name_sort,
            example="Gold",
        ),
        SearchParam(
            "phonetic",
            "string",
            "A portion of the plan's name using some kind of phonetic matching algorithm "
            "(American Soundex, word by word; the first letter must match)",
            "InsurancePlan.name",
            _phonetic_match,
            lambda ctx: C.name_phonetic.is_not(None),
            sort=lambda: C.name_phonetic,
            example="Gould Plann",
        ),
        SearchParam(
            "status",
            "token",
            f"draft | active | retired | unknown (system {_STATUS_SYSTEM})",
            "InsurancePlan.status",
            _enum_match(C.status, InsurancePlanStatus, _STATUS_SYSTEM),
            lambda ctx: C.status.is_not(None),
            _CODE,
            sort=lambda: C.status,
            example="active",
        ),
        SearchParam(
            "type",
            "token",
            "A code for the type of plan",
            "InsurancePlan.type",
            _type_match,
            lambda ctx: _exists(_T),
            _TOKEN,
            sort=lambda: _child_sort(_T.code, _T),
            example="http://terminology.hl7.org/CodeSystem/insurance-plan-type|medical",
        ),
        reference(
            "owned-by",
            "The organization that is providing the health insurance product",
            "InsurancePlan.ownedBy",
            _column_ref("owned_by", ORGANIZATION_TYPES),
            ORGANIZATION_TYPES,
            "190001",
        ),
        reference(
            "administered-by",
            "Product administrator",
            "InsurancePlan.administeredBy",
            _column_ref("administered_by", ORGANIZATION_TYPES),
            ORGANIZATION_TYPES,
            "190001",
        ),
        reference(
            "endpoint",
            "Technical endpoint",
            "InsurancePlan.endpoint",
            (
                _endpoint_match,
                lambda ctx: _exists(_E),
                _endpoint_chain,
                lambda: _child_sort(_E.reference_id, _E),
            ),
            ENDPOINT_TYPES,
            "620000",
        ),
    ]

    return SearchRegistry(
        resource_type="InsurancePlan",
        params={p.name: p for p in params},
        # Σ elements in the R4 InsurancePlan definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "status", "type", "name", "period", "ownedBy"}
            | {"administeredBy", "coverageArea"}
        ),
        includes=(
            *(
                IncludeTarget(
                    "InsurancePlan",
                    name,
                    "Organization",
                    _include_column(prefix, "Organization"),
                )
                for name, (prefix, _element) in _COLUMNS.items()
            ),
            IncludeTarget(
                "InsurancePlan", "endpoint", "Endpoint", _include_endpoint("Endpoint")
            ),
        ),
        # Nothing but `Provenance:target` (added to every registry) points back here.
        revincludes=(),
        default_sort=lambda: [C.insurance_plan_id.desc()],
    )
