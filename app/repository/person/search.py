"""
FHIR R4 Person search parameters (https://www.hl7.org/fhir/R4/person.html#search) plus the
common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from person_search() below. Same
arrangement as app.repository.related_person.search (names, telecom, address, identifier, a
birth date held as a range), plus the repeating `link.target` reference.

Each parameter's SQL reads only the search index (PersonModel's columns and child tables, see
its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, or_, select, true

from app.fhir.search import (
    IncludeTarget,
    MultiValueSort,
    SearchParam,
    SearchRegistry,
)
from app.fhir.search.sql import (
    array_string_match,
    date_match,
    period_match,
    reference_match,
    string_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.person import (
    LINK_TYPES,
    ORGANIZATION_TYPES,
    PersonAddress,
    PersonIdentifier,
    PersonLink,
    PersonModel,
    PersonName,
    PersonTelecom,
)
from app.repository._person_revinclude import person_revincludes
from app.repository._search_targets import MODELED
from app.schemas.enums import AddressUse, AdministrativeGender

R = PersonModel
_ADDRESS_USE_SYSTEM = "http://hl7.org/fhir/address-use"
_GENDER_SYSTEM = "http://hl7.org/fhir/administrative-gender"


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


def _referenced(target: str, inner, ctx):
    """ids of `target` rows (same tenant) matching a chained condition. Does not correlate to
    the outer row - it ranges over the referenced resource."""
    model, id_col = _model(target)
    return select(id_col).where(model.tenant_id == ctx.tenant_id, inner).correlate(None)


def _exists(model, *conditions):
    """Correlated EXISTS against one of the index child tables."""
    return exists(select(literal(1)).where(model.person_pk == R.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per
    resource): its smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.person_pk == R.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(R.updated_at, R.created_at)


# ── _id ──────────────────────────────────────────────────────────────────────


def _id_match(value, modifier, ctx):
    token = parse_token(value)
    if (
        token.system or not (token.code or "").isdigit()
    ):  # ids are the numeric public id
        return false()
    return R.person_id == int(token.code)


# ── gender / address-use (tokens) ───────────────────────────────────


def _gender_match(value, modifier, ctx):
    token = parse_token(value)
    if token.system is not None and token.system != _GENDER_SYSTEM:
        return (
            false()
        )  # another system, or `|code` (no system) — gender is always coded in its own
    if token.code is None:
        return R.gender.is_not(None)
    try:
        return R.gender == AdministrativeGender(token.code)
    except ValueError:
        return false()  # an unknown code matches nothing (not a failed enum cast)


_A = PersonAddress


def _address_use_match(value, modifier, ctx):
    token = parse_token(value)
    if token.system is not None and token.system != _ADDRESS_USE_SYSTEM:
        return false()
    if token.code is None:
        return _exists(_A, _A.use.is_not(None))
    try:
        use = AddressUse(token.code)
    except ValueError:
        return false()
    return _exists(_A, _A.use == use)


# ── birthdate (a date held as the range it covers) ───────────────────────────


def _birthdate_match(value, modifier, ctx):
    return period_match(R.birth_date_start, R.birth_date_end, value)


# ── names (HumanName) ────────────────────────────────────────────────────────

_N = PersonName


def _name_match(value, modifier, ctx):
    # R4: "may match any of the string fields in the HumanName, including
    # family, given, prefix, suffix, suffix, and/or text".
    return _exists(
        _N,
        or_(
            string_match(_N.text, _N.text_norm, value, modifier),
            string_match(_N.family, _N.family_norm, value, modifier),
            array_string_match(_N.given, _N.given_norm, value, modifier),
            array_string_match(_N.prefix, _N.prefix_norm, value, modifier),
            array_string_match(_N.suffix, _N.suffix_norm, value, modifier),
        ),
    )


def _phonetic_match(value, modifier, ctx):
    from app.core.phonetic import phonetic_codes

    codes = phonetic_codes(value)
    if not codes:
        return false()
    # Every word of the query must sound like some family/given word of one name.
    return _exists(_N, and_(*(_N.phonetic.like(f"% {code} %") for code in codes)))


# ── address ──────────────────────────────────────────────────────────────────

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


# ── identifier ────────────────────────────────────────────────

_I = PersonIdentifier


def _identifier_match(value, modifier, ctx):
    if modifier == "text":
        return _exists(
            _I, token_text_match((_I.type_text_norm, _I.type_display_norm), value)
        )
    if modifier == "of-type":
        type_system, type_code, ident = parse_of_type(value)
        return _exists(
            _I,
            _I.type_system == type_system,
            _I.type_code == type_code,
            _I.value == ident,
        )
    return _exists(_I, token_match(_I.system, _I.value, value))


# ── telecom (ContactPoint) ───────────────────────────────────────────────────

_T = PersonTelecom


def _telecom_match(system: str | None):
    """R4 token search on a ContactPoint: `code` matches `value`, the
    optional `system|` part matches `use`. `phone`/`email` also require
    ContactPoint.system to be that kind."""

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


# ── link (0..* references held in PersonLink) ────────────────────────────────

_L = PersonLink


def _link_reference(targets: tuple[str, ...], *filters):
    """(match, present, chain, sort) for `link.target`, held in PersonLink rows; `filters`
    narrows it (`patient` is the rows that name a Patient)."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return _exists(
                _L,
                *filters,
                token_condition(
                    _L.reference_identifier_system,
                    _L.reference_identifier_value,
                    parse_token(value),
                ),
            )
        return _exists(
            _L,
            *filters,
            reference_match(
                _L.reference_type,
                _L.reference_id,
                _L.reference_reference,
                value,
                modifier,
                ctx,
                targets,
                str,
            ),
        )

    def present(ctx):
        return _exists(
            _L,
            *filters,
            or_(
                _L.reference_reference.is_not(None),
                _L.reference_identifier_value.is_not(None),
            ),
        )

    def chain(target, inner, ctx):
        return _exists(
            _L,
            *filters,
            _L.reference_type == target,
            _L.reference_id.in_(_referenced(target, inner, ctx)),
        )

    def sort():
        return _child_sort(_L.reference_id, _L, *filters)

    return match, present, chain, sort


# ── organization (managingOrganization, held on the row) ─────────────────────


def _organization_reference():
    """(match, present, chain, sort) for `organization`, held as `organization_*` columns."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return token_condition(
                R.organization_identifier_system,
                R.organization_identifier_value,
                parse_token(value),
            )
        return reference_match(
            R.organization_type,
            R.organization_id,
            R.organization_reference,
            value,
            modifier,
            ctx,
            ORGANIZATION_TYPES,
            str,
        )

    def present(ctx):
        return or_(
            R.organization_reference.is_not(None),
            R.organization_identifier_value.is_not(None),
        )

    def chain(target, inner, ctx):
        return and_(
            R.organization_type == target,
            R.organization_id.in_(_referenced(target, inner, ctx)),
        )

    return match, present, chain, lambda: R.organization_id


# ── _include / _revinclude ───────────────────────────────────────────────────

# reference parameter over `link.target` -> the types it covers
_LINK_PARAMS = {
    "link": LINK_TYPES,
    "patient": ("Patient",),
    "practitioner": ("Practitioner",),
    "relatedperson": ("RelatedPerson",),
}


async def _load(session, ctx, resource_type: str, ids) -> list:
    if not ids:
        return []
    model, id_col = _model(resource_type)
    stmt = select(model).where(model.tenant_id == ctx.tenant_id, id_col.in_(ids))
    return list((await session.execute(stmt)).scalars())


def _include_link(resource_type: str):
    async def fetch(session, ctx, persons):
        ids = select(_L.reference_id).where(
            _L.person_pk.in_({p.id for p in persons}),
            _L.reference_type == resource_type,
            _L.reference_id.is_not(None),
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars()),
        )

    return fetch


def _include_organization(resource_type: str):
    async def fetch(session, ctx, persons):
        ids = {
            p.organization_id
            for p in persons
            if p.organization_type == resource_type and p.organization_id
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def revinclude_persons(param: str, resource_type: str, key):
    """_revinclude=Person:link / :patient / :practitioner / :relatedperson / :organization -
    persons whose `param` names one of the matched rows of `resource_type`."""

    async def fetch(session, ctx, rows):
        ids = {key(r) for r in rows}
        if param == "organization":
            condition = and_(
                R.organization_type == resource_type, R.organization_id.in_(ids)
            )
        else:
            condition = R.id.in_(
                select(_L.person_pk).where(
                    _L.reference_type == resource_type, _L.reference_id.in_(ids)
                )
            )
        stmt = select(R).where(R.tenant_id == ctx.tenant_id, condition)
        return list((await session.execute(stmt)).scalars())

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders Person rows."""
    from app.fhir.mappers.person import to_fhir_person
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "Person",
            lambda r: r.person_id,
            to_fhir_person,
            "persons",
        )
    )


# ── registry ─────────────────────────────────────────────────────────────────

_city, _city_present = _address_part("city")
_state, _state_present = _address_part("state")
_country, _country_present = _address_part("country")
_postal, _postal_present = _address_part("postal_code")

_STRING = frozenset({"exact", "contains", "missing"})
_TELECOM = frozenset({"not", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}


@cache
def person_search() -> SearchRegistry:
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
            "Logical id of the resource (the public person id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: R.person_id,
            example="860000",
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
            "A server defined search that may match any of the string fields in the Address, including line, "
            "city, district, state, country, postalCode, and/or text",
            "Person.address",
            _address_match,
            lambda ctx: _exists(_A),
            _STRING,
            example="Main St",
        ),
        SearchParam(
            "address-city",
            "string",
            "A city specified in an address",
            "Person.address.city",
            _city,
            _city_present,
            _STRING,
            sort=lambda: _child_sort(_A.city_norm, _A),
            example="Boston",
        ),
        SearchParam(
            "address-country",
            "string",
            "A country specified in an address",
            "Person.address.country",
            _country,
            _country_present,
            _STRING,
            sort=lambda: _child_sort(_A.country_norm, _A),
            example="US",
        ),
        SearchParam(
            "address-postalcode",
            "string",
            "A postal code specified in an address",
            "Person.address.postalCode",
            _postal,
            _postal_present,
            _STRING,
            sort=lambda: _child_sort(_A.postal_code_norm, _A),
            example="02110",
        ),
        SearchParam(
            "address-state",
            "string",
            "A state specified in an address",
            "Person.address.state",
            _state,
            _state_present,
            _STRING,
            sort=lambda: _child_sort(_A.state_norm, _A),
            example="MA",
        ),
        SearchParam(
            "address-use",
            "token",
            f"A use code specified in an address (home | work | temp | old | billing; system {_ADDRESS_USE_SYSTEM})",
            "Person.address.use",
            _address_use_match,
            lambda ctx: _exists(_A, _A.use.is_not(None)),
            frozenset({"not", "missing"}),
            example="home",
        ),
        SearchParam(
            "birthdate",
            "date",
            "The person's date of birth (a partial date such as 1990 or 1990-05 is matched as the range it covers)",
            "Person.birthDate",
            _birthdate_match,
            lambda ctx: R.birth_date_start.is_not(None),
            sort=lambda: R.birth_date_start,
            example="ge1990-01-01",
        ),
        SearchParam(
            "email",
            "token",
            "A value in an email contact (ContactPoint.value where system = email)",
            "Person.telecom.where(system='email')",
            _telecom_match("email"),
            _telecom_present("email"),
            _TELECOM,
            example="peter@example.org",
        ),
        SearchParam(
            "gender",
            "token",
            f"Gender of the person (male | female | other | unknown; system {_GENDER_SYSTEM})",
            "Person.gender",
            _gender_match,
            lambda ctx: R.gender.is_not(None),
            frozenset({"not", "missing"}),
            sort=lambda: R.gender,
            example="female",
        ),
        SearchParam(
            "identifier",
            "token",
            "An Identifier of the Person",
            "Person.identifier",
            _identifier_match,
            lambda ctx: _exists(_I),
            frozenset({"text", "not", "of-type", "missing"}),
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/person|P-1",
            modifier_docs={
                "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
            },
        ),
        SearchParam(
            "name",
            "string",
            "A server defined search that may match any of the string fields in the HumanName, including "
            "family, given, prefix, suffix, and/or text",
            "Person.name",
            _name_match,
            lambda ctx: _exists(_N),
            _STRING,
            sort=lambda: _child_sort(_N.family_norm, _N),
            example="Chalmers",
        ),
        reference(
            "link",
            "Any link to a record of the same individual",
            "Person.link.target",
            _link_reference(LINK_TYPES),
            LINK_TYPES,
            "Patient/10001",
        ),
        reference(
            "organization",
            "The organization at which this person record is being managed",
            "Person.managingOrganization",
            _organization_reference(),
            ORGANIZATION_TYPES,
            "190001",
        ),
        reference(
            "patient",
            "A linked record that is a patient",
            "Person.link.target.where(resolve() is Patient)",
            _link_reference(("Patient",), _L.reference_type == "Patient"),
            ("Patient",),
            "10001",
        ),
        reference(
            "practitioner",
            "A linked record that is a practitioner",
            "Person.link.target.where(resolve() is Practitioner)",
            _link_reference(("Practitioner",), _L.reference_type == "Practitioner"),
            ("Practitioner",),
            "30001",
        ),
        reference(
            "relatedperson",
            "A linked record that is a related person",
            "Person.link.target.where(resolve() is RelatedPerson)",
            _link_reference(("RelatedPerson",), _L.reference_type == "RelatedPerson"),
            ("RelatedPerson",),
            "300000",
        ),
        SearchParam(
            "phone",
            "token",
            "A value in a phone contact (ContactPoint.value where system = phone)",
            "Person.telecom.where(system='phone')",
            _telecom_match("phone"),
            _telecom_present("phone"),
            _TELECOM,
            example="555-9988",
        ),
        SearchParam(
            "phonetic",
            "string",
            "A portion of name using some kind of phonetic matching algorithm "
            "(American Soundex, word by word; the first letter must match)",
            "Person.name",
            _phonetic_match,
            lambda ctx: _exists(_N, _N.phonetic.is_not(None)),
            example="Chalmurs",
        ),
        SearchParam(
            "telecom",
            "token",
            "The value in any kind of contact (ContactPoint.value; `use|value` also matches the use)",
            "Person.telecom",
            _telecom_match(None),
            _telecom_present(None),
            _TELECOM,
            example="555-9988",
        ),
    ]

    return SearchRegistry(
        resource_type="Person",
        params={p.name: p for p in params},
        # Σ elements in the R4 Person definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"name", "telecom", "gender", "birthDate", "managingOrganization", "active"}
        ),
        # Person has no element with min cardinality 1.
        mandatory_elements=frozenset(),
        includes=(
            *(
                IncludeTarget("Person", name, t, _include_link(t))
                for name, targets in _LINK_PARAMS.items()
                for t in targets
                if t in _MODELED
            ),
            *(
                IncludeTarget("Person", "organization", t, _include_organization(t))
                for t in ORGANIZATION_TYPES
                if t in _MODELED
            ),
        ),
        # A Person can link to another Person.
        revincludes=person_revincludes(("link",), "Person", lambda x: x.person_id),
        default_sort=lambda: [R.person_id.desc()],
    )
