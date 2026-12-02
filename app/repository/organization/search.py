"""
FHIR R4 Organization search parameters
(https://www.hl7.org/fhir/R4/organization.html#search) plus the common
`_id` / `_lastUpdated`, declared once for app.fhir.search: parsing,
SQL, `_sort`, `_include`, and the OpenAPI docs all come from
ORGANIZATION_SEARCH below.

Each parameter's SQL reads only the search index (OrganizationModel's
columns and child tables, see its docstring) — never `content`.
"""

from __future__ import annotations

import itertools
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, or_, select, true
from sqlalchemy.orm import aliased

from app.repository._basic_revinclude import column_basic_revincludes
from app.fhir.search import (
    IncludeTarget,
    MultiValueSort,
    SearchError,
    SearchParam,
    SearchRegistry,
)
from app.fhir.search.sql import (
    ArrayAggregate,
    array_string_match,
    coded_token_match,
    date_match,
    earliest,
    reference_match,
    reference_target,
    string_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.organization import (
    OrganizationAddress,
    OrganizationEndpoint,
    OrganizationIdentifier,
    OrganizationModel,
    OrganizationType,
)
from app.repository._account_revinclude import account_revincludes
from app.repository._audit_event_revinclude import audit_event_revincludes
from app.repository._care_plan_revinclude import performer_care_plan_revincludes
from app.repository._care_team_revinclude import participant_care_team_revincludes
from app.repository._charge_item_revinclude import charge_item_revincludes
from app.repository._claim_response_revinclude import (
    claim_response_revincludes,
)
from app.repository._claim_revinclude import claim_revincludes
from app.repository._communication_request_revinclude import (
    column_communication_request_revincludes,
    reference_communication_request_revincludes,
)
from app.repository._communication_revinclude import (
    column_communication_revincludes,
    reference_communication_revincludes,
)
from app.repository._composition_revinclude import reference_composition_revincludes
from app.repository._consent_revinclude import reference_consent_revincludes
from app.repository._contract_revinclude import reference_contract_revincludes
from app.repository._coverage_eligibility_request_revinclude import (
    coverage_eligibility_request_revincludes,
)
from app.repository._coverage_eligibility_response_revinclude import (
    coverage_eligibility_response_revincludes,
)
from app.repository._coverage_revinclude import coverage_revincludes
from app.repository._device_request_revinclude import device_request_revincludes
from app.repository._device_revinclude import column_device_revincludes
from app.repository._document_manifest_revinclude import (
    reference_document_manifest_revincludes,
)
from app.repository._document_reference_revinclude import (
    column_document_reference_revincludes,
    reference_document_reference_revincludes,
)
from app.repository._encounter_revinclude import service_provider_encounter_revincludes
from app.repository._episode_of_care_revinclude import (
    column_episode_of_care_revincludes,
)
from app.repository._explanation_of_benefit_revinclude import (
    explanation_of_benefit_revincludes,
)
from app.repository._flag_revinclude import column_flag_revincludes
from app.repository._goal_revinclude import column_goal_revincludes
from app.repository._group_revinclude import (
    managing_entity_group_revincludes,
)
from app.repository._imaging_study_revinclude import imaging_study_revincludes
from app.repository._insurance_plan_revinclude import insurance_plan_revincludes
from app.repository._invoice_revinclude import invoice_revincludes
from app.repository._linkage_revinclude import reference_linkage_revincludes
from app.repository._measure_report_revinclude import (
    column_measure_report_revincludes,
)
from app.repository._media_revinclude import media_revincludes
from app.repository._medication_dispense_revinclude import (
    reference_medication_dispense_revincludes,
)
from app.repository._medication_knowledge_revinclude import (
    column_medication_knowledge_revincludes,
)
from app.repository._medication_request_revinclude import (
    column_medication_request_revincludes,
)
from app.repository._medication_revinclude import column_medication_revincludes
from app.repository._medication_statement_revinclude import (
    column_medication_statement_revincludes,
)
from app.repository._message_header_revinclude import message_header_revincludes
from app.repository._organization_affiliation_revinclude import (
    organization_affiliation_revincludes,
)
from app.repository._payment_notice_revinclude import payment_notice_revincludes
from app.repository._payment_reconciliation_revinclude import (
    payment_reconciliation_revincludes,
)
from app.repository._person_revinclude import person_revincludes
from app.repository._questionnaire_response_revinclude import (
    column_questionnaire_response_revincludes,
)
from app.repository._research_study_revinclude import research_study_revincludes
from app.repository._service_request_revinclude import (
    column_service_request_revincludes,
    performer_service_request_revincludes,
)
from app.repository._supply_delivery_revinclude import supply_delivery_revincludes
from app.repository._supply_request_revinclude import supply_request_revincludes
from app.repository._task_revinclude import column_task_revincludes
from app.schemas.enums import AddressUse

Org = OrganizationModel
_ADDRESS_USE_SYSTEM = "http://hl7.org/fhir/address-use"
_cte_names = itertools.count(1)


def _exists(model, *conditions):
    """Correlated EXISTS against one of the index child tables."""
    return exists(
        select(literal(1)).where(model.organization_pk == Org.id, *conditions)
    )


def _child_sort(column, model):
    """_sort key for a parameter held in a child table (several values per
    resource): its smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column)).where(model.organization_pk == Org.id).scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def _name_sort():
    """_sort key for `name`, whose expression is `name | alias`: the name or
    any alias, whichever comes first in the requested order."""
    return MultiValueSort(
        ascending=earliest(
            Org.name_norm, ArrayAggregate(Org.alias_norm, "min"), descending=False
        ),
        descending=earliest(
            Org.name_norm, ArrayAggregate(Org.alias_norm, "max"), descending=True
        ),
    )


def last_updated():
    return func.coalesce(Org.updated_at, Org.created_at)


# ── _id / _lastUpdated ───────────────────────────────────────────────────────


def _id_match(value, modifier, ctx):
    token = parse_token(value)
    if (
        token.system or not (token.code or "").isdigit()
    ):  # ids are the numeric public id
        return false()
    return Org.organization_id == int(token.code)


# ── active / address-use (tokens with a fixed code system) ───────────────────


def _active_match(value, modifier, ctx):
    token = parse_token(value)
    if token.code not in ("true", "false") or token.system:  # boolean: no code system
        raise SearchError(value, f"'active' takes true or false, not '{value}'.")
    return Org.active.is_(token.code == "true")


def _address_use_match(value, modifier, ctx):
    token = parse_token(value)
    if token.system is not None and token.system != _ADDRESS_USE_SYSTEM:
        return false()  # another system, or `|code` (no system) — address-use is always coded in its own
    if token.code is None:
        return _exists(OrganizationAddress, OrganizationAddress.use.is_not(None))
    try:
        use = AddressUse(token.code)
    except ValueError:
        return false()
    return _exists(OrganizationAddress, OrganizationAddress.use == use)


# ── strings ──────────────────────────────────────────────────────────────────


def _name_match(value, modifier, ctx):
    return or_(
        string_match(Org.name, Org.name_norm, value, modifier),
        array_string_match(Org.alias, Org.alias_norm, value, modifier),
    )


def _phonetic_match(value, modifier, ctx):
    from app.core.phonetic import phonetic_codes

    codes = phonetic_codes(value)
    if not codes:
        return false()
    # Every word of the query must sound like some word of the name.
    return and_(*(Org.name_phonetic.like(f"% {code} %") for code in codes))


_A = OrganizationAddress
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


# ── identifier / type ────────────────────────────────────────────────────────

_I = OrganizationIdentifier
_T = OrganizationType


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


def _type_match(value, modifier, ctx):
    return _exists(
        _T,
        coded_token_match(
            _T.system, _T.code, value, modifier, (_T.text_norm, _T.display_norm)
        ),
    )


# ── references ───────────────────────────────────────────────────────────────


def _partof_match(value, modifier, ctx):
    if modifier == "identifier":
        return token_condition(
            Org.partof_identifier_system,
            Org.partof_identifier_value,
            parse_token(value),
        )
    return reference_match(
        Org.partof_type,
        Org.partof_id,
        Org.partof_reference,
        value,
        modifier,
        ctx,
        ("Organization",),
        str,
    )


def _partof_present(ctx):
    return or_(
        Org.partof_reference.is_not(None), Org.partof_identifier_value.is_not(None)
    )


def _partof_hierarchy(value, direction, ctx, max_depth: int = 100):
    """`partof:below=X` — organizations anywhere below X in the partOf
    hierarchy (partOf is X, or an organization below X). `partof:above=X` —
    organizations whose partOf is X or one of X's ancestors. Walked with a
    recursive CTE, scoped to the caller's tenant."""
    ref = reference_target(value, None, ("Organization",), ctx.fhir_base)
    if ref is None or ref.url is not None:
        return false()
    x = int(ref.resource_id)
    seed, step_org = aliased(Org), aliased(Org)
    name = f"partof_{direction}_{next(_cte_names)}"
    if direction == "below":
        tree = (
            select(seed.organization_id.label("oid"), literal(1).label("depth"))
            .where(seed.partof_id == x, seed.tenant_id == ctx.tenant_id)
            .cte(name=name, recursive=True)
        )
        tree = tree.union_all(
            select(step_org.organization_id, tree.c.depth + 1).where(
                step_org.partof_id == tree.c.oid,
                step_org.tenant_id == ctx.tenant_id,
                tree.c.depth < max_depth,
            )
        )
        return Org.organization_id.in_(select(tree.c.oid))
    tree = (
        select(
            seed.organization_id.label("oid"),
            seed.partof_id.label("pid"),
            literal(1).label("depth"),
        )
        .where(seed.organization_id == x, seed.tenant_id == ctx.tenant_id)
        .cte(name=name, recursive=True)
    )
    tree = tree.union_all(
        select(step_org.organization_id, step_org.partof_id, tree.c.depth + 1).where(
            step_org.organization_id == tree.c.pid,
            step_org.tenant_id == ctx.tenant_id,
            tree.c.depth < max_depth,
        )
    )
    return or_(Org.partof_id == x, Org.partof_id.in_(select(tree.c.oid)))


def _partof_chain(target, inner, ctx):
    """`partof.<param>=v`: partOf points at an Organization (same tenant)
    matching `<param>=v`. The subquery deliberately doesn't correlate to
    the outer organization row — it ranges over the referenced one."""
    referenced = (
        select(Org.organization_id)
        .where(Org.tenant_id == ctx.tenant_id, inner)
        .correlate(None)
    )
    return Org.partof_id.in_(referenced)


_E = OrganizationEndpoint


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


# ── _include / _revinclude ───────────────────────────────────────────────────


async def _fetch(session, stmt) -> list:
    return list((await session.execute(stmt)).scalars().all())


async def _include_partof(session, ctx, orgs):
    """_include=Organization:partof — the parents of these organizations."""
    parents = {o.partof_id for o in orgs if o.partof_id is not None}
    if not parents:
        return []
    return await _fetch(
        session,
        select(Org).where(
            Org.tenant_id == ctx.tenant_id, Org.organization_id.in_(parents)
        ),
    )


async def _revinclude_partof(session, ctx, orgs):
    """_revinclude=Organization:partof — the children of these organizations."""
    ids = {o.organization_id for o in orgs}
    return await _fetch(
        session,
        select(Org).where(Org.tenant_id == ctx.tenant_id, Org.partof_id.in_(ids)),
    )


async def _revinclude_location_organization(session, ctx, orgs):
    """_revinclude=Location:organization — Locations whose
    managingOrganization is one of these organizations."""
    from app.models.location import LocationModel as Loc

    ids = {o.organization_id for o in orgs}
    return await _fetch(
        session,
        select(Loc).where(
            Loc.tenant_id == ctx.tenant_id, Loc.managing_organization_id.in_(ids)
        ),
    )


async def _include_endpoint(session, ctx, orgs):
    """_include=Organization:endpoint — the endpoints these organizations
    point at (only those that are Endpoint resources on this server)."""
    from app.models.endpoint import EndpointModel as Ep

    ids = select(OrganizationEndpoint.reference_id).where(
        OrganizationEndpoint.organization_pk.in_({o.id for o in orgs}),
        OrganizationEndpoint.reference_id.is_not(None),
    )
    return await _fetch(
        session,
        select(Ep).where(Ep.tenant_id == ctx.tenant_id, Ep.endpoint_id.in_(ids)),
    )


async def _revinclude_endpoint_organization(session, ctx, orgs):
    """_revinclude=Endpoint:organization — Endpoints whose
    managingOrganization is one of these organizations."""
    from app.models.endpoint import EndpointModel as Ep

    ids = {o.organization_id for o in orgs}
    return await _fetch(
        session,
        select(Ep).where(
            Ep.tenant_id == ctx.tenant_id, Ep.managing_organization_id.in_(ids)
        ),
    )


async def _revinclude_practitioner_role_organization(session, ctx, orgs):
    """_revinclude=PractitionerRole:organization — the roles whose
    `organization` is one of these organizations."""
    from app.models.practitioner_role import PractitionerRoleModel as PR

    ids = {o.organization_id for o in orgs}
    return await _fetch(
        session,
        select(PR).where(PR.tenant_id == ctx.tenant_id, PR.organization_id.in_(ids)),
    )


async def _revinclude_patient_general_practitioner(session, ctx, orgs):
    """_revinclude=Patient:general-practitioner — patients whose
    generalPractitioner is one of these organizations."""
    from app.repository.patient.search import revinclude_patients_via_reference

    return await revinclude_patients_via_reference(
        "general-practitioner", "Organization", lambda o: o.organization_id
    )(session, ctx, orgs)


async def _revinclude_patient_organization(session, ctx, orgs):
    """_revinclude=Patient:organization — patients managed by these organizations."""
    from app.repository.patient.search import revinclude_patients_by_organization

    return await revinclude_patients_by_organization(session, ctx, orgs)


async def _revinclude_healthcare_service_organization(session, ctx, orgs):
    """_revinclude=HealthcareService:organization — HealthcareServices
    whose providedBy is one of these organizations."""
    from app.models.healthcare_service import HealthcareServiceModel as HS

    ids = {o.organization_id for o in orgs}
    return await _fetch(
        session,
        select(HS).where(HS.tenant_id == ctx.tenant_id, HS.provided_by_id.in_(ids)),
    )


def _register_kind() -> None:
    """How the search engine identifies and renders Organization rows —
    for Organization searches and for Organizations included by others."""
    from app.fhir.mappers.organization import to_fhir_organization
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "Organization",
            lambda o: o.organization_id,
            to_fhir_organization,
            "organizations",
        )
    )


# ── registry ─────────────────────────────────────────────────────────────────

_city, _city_present = _address_part("city")
_state, _state_present = _address_part("state")
_country, _country_present = _address_part("country")
_postal, _postal_present = _address_part("postal_code")

_STRING = frozenset({"exact", "contains", "missing"})


@cache
def organization_search() -> SearchRegistry:
    _register_kind()
    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public organization id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: Org.organization_id,
            example="190001",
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
            "Is the Organization record active",
            "Organization.active",
            _active_match,
            lambda ctx: Org.active.is_not(None),
            frozenset({"not", "missing"}),
            sort=lambda: Org.active,
            example="true",
            modifier_docs={
                "not": "`:not` — active is not this value, or is not recorded at all."
            },
        ),
        SearchParam(
            "address",
            "string",
            "A server defined search that may match any of the string fields in the Address, including line, "
            "city, district, state, country, postalCode, and/or text",
            "Organization.address",
            _address_match,
            lambda ctx: _exists(_A),
            _STRING,
            example="Main St",
        ),
        SearchParam(
            "address-city",
            "string",
            "A city specified in an address",
            "Organization.address.city",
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
            "Organization.address.country",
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
            "Organization.address.postalCode",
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
            "Organization.address.state",
            _state,
            _state_present,
            _STRING,
            sort=lambda: _child_sort(_A.state_norm, _A),
            example="MA",
        ),
        SearchParam(
            "address-use",
            "token",
            "A use code specified in an address (home | work | temp | old | billing; system "
            f"{_ADDRESS_USE_SYSTEM})",
            "Organization.address.use",
            _address_use_match,
            lambda ctx: _exists(_A, _A.use.is_not(None)),
            frozenset({"not", "missing"}),
            example="work",
        ),
        SearchParam(
            "endpoint",
            "reference",
            "Technical endpoints providing access to services operated for the organization",
            "Organization.endpoint",
            _endpoint_match,
            lambda ctx: _exists(_E),
            frozenset({"identifier", "missing"}),
            targets=("Endpoint",),
            example="Endpoint/1",
        ),
        SearchParam(
            "identifier",
            "token",
            "Any identifier for the organization (not the accreditation issuer's identifier)",
            "Organization.identifier",
            _identifier_match,
            lambda ctx: _exists(_I),
            frozenset({"text", "not", "of-type", "missing"}),
            sort=lambda: _child_sort(_I.value, _I),
            example="http://hl7.org/fhir/sid/us-npi|1234567893",
            modifier_docs={
                "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
            },
        ),
        SearchParam(
            "name",
            "string",
            "A portion of the organization's name or alias",
            "Organization.name | Organization.alias",
            _name_match,
            lambda ctx: or_(Org.name.is_not(None), Org.alias.is_not(None)),
            _STRING,
            sort=_name_sort,
            example="General",
        ),
        SearchParam(
            "partof",
            "reference",
            "An organization of which this organization forms a part",
            "Organization.partOf",
            _partof_match,
            _partof_present,
            frozenset({"identifier", "above", "below", "missing"}),
            targets=("Organization",),
            chain=_partof_chain,
            chain_targets={"Organization": organization_search},
            hierarchy=_partof_hierarchy,
            sort=lambda: Org.partof_id,
            example="Organization/190001",
            modifier_docs={
                "below": "`:below` — organizations anywhere below the given one in the partOf hierarchy (children, grandchildren, ...).",
                "above": "`:above` — organizations whose partOf is the given one or any of its ancestors.",
            },
        ),
        SearchParam(
            "phonetic",
            "string",
            "A portion of the organization's name using some kind of phonetic matching algorithm "
            "(American Soundex, word by word; the first letter must match)",
            "Organization.name",
            _phonetic_match,
            lambda ctx: Org.name_phonetic.is_not(None),
            sort=lambda: Org.name_phonetic,
            example="Generel Hospitel",
        ),
        SearchParam(
            "type",
            "token",
            "A code for the type of organization",
            "Organization.type",
            _type_match,
            lambda ctx: _exists(_T),
            frozenset({"text", "not", "in", "not-in", "above", "below", "missing"}),
            sort=lambda: _child_sort(_T.code, _T),
            example="http://terminology.hl7.org/CodeSystem/organization-type|prov",
        ),
    ]

    return SearchRegistry(
        resource_type="Organization",
        params={p.name: p for p in params},
        summary_elements=frozenset({"identifier", "active", "type", "name", "partOf"}),
        includes=(
            IncludeTarget("Organization", "partof", "Organization", _include_partof),
            IncludeTarget("Organization", "endpoint", "Endpoint", _include_endpoint),
        ),
        revincludes=(
            *column_basic_revincludes(
                ("author",), "author", "Organization", lambda x: x.organization_id
            ),
            *reference_linkage_revincludes(
                ("author",), "Organization", lambda x: x.organization_id
            ),
            *reference_contract_revincludes(
                (
                    "authority",
                    "signer",
                ),
                "Organization",
                lambda x: x.organization_id,
            ),
            *reference_document_manifest_revincludes(
                (
                    "author",
                    "recipient",
                ),
                "Organization",
                lambda x: x.organization_id,
            ),
            *message_header_revincludes(
                (
                    "sender",
                    "responsible",
                    "receiver",
                ),
                "Organization",
                lambda x: x.organization_id,
            ),
            *research_study_revincludes(
                ("sponsor",), "Organization", lambda x: x.organization_id
            ),
            *organization_affiliation_revincludes(
                (
                    "primary-organization",
                    "participating-organization",
                    "network",
                ),
                "Organization",
                lambda x: x.organization_id,
            ),
            *person_revincludes(
                ("organization",), "Organization", lambda x: x.organization_id
            ),
            *supply_delivery_revincludes(
                ("supplier",), "Organization", lambda x: x.organization_id
            ),
            *supply_request_revincludes(
                (
                    "requester",
                    "subject",
                    "supplier",
                ),
                "Organization",
                lambda x: x.organization_id,
            ),
            *device_request_revincludes(
                (
                    "requester",
                    "performer",
                ),
                "Organization",
                lambda x: x.organization_id,
            ),
            *media_revincludes(
                ("operator",), "Organization", lambda x: x.organization_id
            ),
            *imaging_study_revincludes(
                ("performer",), "Organization", lambda x: x.organization_id
            ),
            *payment_reconciliation_revincludes(
                (
                    "payment-issuer",
                    "requestor",
                ),
                "Organization",
                lambda x: x.organization_id,
            ),
            *payment_notice_revincludes(
                ("provider",), "Organization", lambda x: x.organization_id
            ),
            *insurance_plan_revincludes(
                ("owned-by", "administered-by"),
                "Organization",
                lambda x: x.organization_id,
            ),
            *explanation_of_benefit_revincludes(
                ("care-team", "provider", "payee"),
                "Organization",
                lambda x: x.organization_id,
            ),
            *invoice_revincludes(
                ("issuer", "recipient", "participant"),
                "Organization",
                lambda x: x.organization_id,
            ),
            *charge_item_revincludes(
                (
                    "enterer",
                    "performer-actor",
                    "performing-organization",
                    "requesting-organization",
                ),
                "Organization",
                lambda x: x.organization_id,
            ),
            *account_revincludes(
                ("subject", "owner"), "Organization", lambda x: x.organization_id
            ),
            *claim_response_revincludes(
                ("requestor", "insurer"), "Organization", lambda x: x.organization_id
            ),
            *claim_revincludes(
                ("care-team", "provider", "insurer", "payee"),
                "Organization",
                lambda x: x.organization_id,
            ),
            *coverage_eligibility_response_revincludes(
                ("requestor", "insurer"), "Organization", lambda x: x.organization_id
            ),
            *coverage_eligibility_request_revincludes(
                ("provider",), "Organization", lambda x: x.organization_id
            ),
            *coverage_revincludes(
                ("policy-holder", "payor"), "Organization", lambda x: x.organization_id
            ),
            *audit_event_revincludes(
                ("agent", "source"), "Organization", lambda x: x.organization_id
            ),
            *reference_composition_revincludes(
                ("author", "attester"), "Organization", lambda x: x.organization_id
            ),
            *column_device_revincludes(
                ("organization",), "owner", "Organization", lambda x: x.organization_id
            ),
            *column_measure_report_revincludes(
                ("reporter",), "reporter", "Organization", lambda x: x.organization_id
            ),
            *column_communication_request_revincludes(
                ("requester",), "requester", "Organization", lambda x: x.organization_id
            ),
            *column_communication_request_revincludes(
                ("sender",), "sender", "Organization", lambda x: x.organization_id
            ),
            *reference_communication_request_revincludes(
                ("recipient",), "Organization", lambda x: x.organization_id
            ),
            *column_communication_revincludes(
                ("sender",), "sender", "Organization", lambda x: x.organization_id
            ),
            *reference_communication_revincludes(
                ("recipient",), "Organization", lambda x: x.organization_id
            ),
            *reference_consent_revincludes(
                ("organization", "consentor", "actor"),
                "Organization",
                lambda x: x.organization_id,
            ),
            *column_flag_revincludes(
                ("subject",), "subject", "Organization", lambda x: x.organization_id
            ),
            *column_flag_revincludes(
                ("author",), "author", "Organization", lambda x: x.organization_id
            ),
            *column_task_revincludes(
                ("owner",), "owner", "Organization", lambda x: x.organization_id
            ),
            *column_task_revincludes(
                ("requester",), "requester", "Organization", lambda x: x.organization_id
            ),
            *reference_medication_dispense_revincludes(
                "performer", "Organization", lambda x: x.organization_id
            ),
            *column_medication_statement_revincludes(
                ("source",), "source", "Organization", lambda x: x.organization_id
            ),
            *column_questionnaire_response_revincludes(
                ("author",), "author", "Organization", lambda x: x.organization_id
            ),
            *column_document_reference_revincludes(
                ("authenticator",),
                "authenticator",
                "Organization",
                lambda x: x.organization_id,
            ),
            *column_document_reference_revincludes(
                ("custodian",),
                "custodian",
                "Organization",
                lambda x: x.organization_id,
            ),
            *reference_document_reference_revincludes(
                "author", "Organization", lambda x: x.organization_id
            ),
            *column_episode_of_care_revincludes(
                "organization",
                "managing_organization",
                "Organization",
                lambda x: x.organization_id,
            ),
            *performer_care_plan_revincludes(
                "Organization", lambda x: x.organization_id
            ),
            *participant_care_team_revincludes(
                "Organization", lambda o: o.organization_id
            ),
            *managing_entity_group_revincludes(
                "Organization", lambda o: o.organization_id
            ),
            *column_medication_request_revincludes(
                ("requester",), "requester", "Organization", lambda o: o.organization_id
            ),
            *column_medication_request_revincludes(
                ("intended-performer",),
                "performer",
                "Organization",
                lambda o: o.organization_id,
            ),
            *column_medication_request_revincludes(
                ("intended-dispenser",),
                "dispenser",
                "Organization",
                lambda o: o.organization_id,
            ),
            *column_medication_revincludes(
                ("manufacturer",),
                "manufacturer",
                "Organization",
                lambda o: o.organization_id,
            ),
            *column_medication_knowledge_revincludes(
                ("manufacturer",),
                "manufacturer",
                "Organization",
                lambda o: o.organization_id,
            ),
            *column_goal_revincludes(
                ("subject",), "subject", "Organization", lambda o: o.organization_id
            ),
            *column_service_request_revincludes(
                ("requester",), "requester", "Organization", lambda o: o.organization_id
            ),
            *performer_service_request_revincludes(
                "Organization", lambda o: o.organization_id
            ),
            *service_provider_encounter_revincludes(lambda o: o.organization_id),
            IncludeTarget(
                "Organization",
                "partof",
                "Organization",
                _revinclude_partof,
                reverse=True,
            ),
            IncludeTarget(
                "Location",
                "organization",
                "Organization",
                _revinclude_location_organization,
                reverse=True,
            ),
            IncludeTarget(
                "HealthcareService",
                "organization",
                "Organization",
                _revinclude_healthcare_service_organization,
                reverse=True,
            ),
            IncludeTarget(
                "Endpoint",
                "organization",
                "Organization",
                _revinclude_endpoint_organization,
                reverse=True,
            ),
            IncludeTarget(
                "PractitionerRole",
                "organization",
                "Organization",
                _revinclude_practitioner_role_organization,
                reverse=True,
            ),
            IncludeTarget(
                "Patient",
                "general-practitioner",
                "Organization",
                _revinclude_patient_general_practitioner,
                reverse=True,
            ),
            IncludeTarget(
                "Patient",
                "organization",
                "Organization",
                _revinclude_patient_organization,
                reverse=True,
            ),
        ),
        default_sort=lambda: [Org.organization_id.desc()],
    )
