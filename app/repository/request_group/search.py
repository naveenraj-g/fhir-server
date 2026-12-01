"""
FHIR R4 RequestGroup search parameters (https://www.hl7.org/fhir/R4/requestgroup.html#search)
plus the common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL,
`_sort`, `_include` / `_revinclude`, and the OpenAPI docs all come from request_group_search()
below. `instantiates-uri` and `instantiates-canonical` work as on ServiceRequest.

Each parameter's SQL reads only the search index (RequestGroupModel's columns and child tables,
see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, not_, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import (
    coded_token_match,
    date_match,
    period_match,
    reference_match,
    token_condition,
    token_match,
    token_text_match,
    uri_match,
)
from app.fhir.search.values import like_escape, parse_of_type, parse_token, unescape
from app.models.request_group import (
    AUTHOR_TYPES,
    ENCOUNTER_TYPES,
    REFERENCE_PARAMS,
    REFERENCE_TYPES,
    SUBJECT_TYPES,
    RequestGroupIdentifier,
    RequestGroupInstantiatesUri,
    RequestGroupIntent,
    RequestGroupModel,
    RequestGroupPriority,
    RequestGroupReference,
    RequestGroupStatus,
    RequestGroupToken,
)
from app.repository._care_plan_revinclude import activity_care_plan_revincludes
from app.repository._search_targets import MODELED

C = RequestGroupModel
_I = RequestGroupIdentifier
_Tk = RequestGroupToken
_R = RequestGroupReference
_STATUS_SYSTEM = "http://hl7.org/fhir/request-status"
_INTENT_SYSTEM = "http://hl7.org/fhir/request-intent"
_PRIORITY_SYSTEM = "http://hl7.org/fhir/request-priority"
_U = RequestGroupInstantiatesUri
# search parameter -> (column prefix, target types) of a reference held on the row
_COLUMNS = {
    "subject": ("subject", SUBJECT_TYPES),
    "patient": ("subject", ("Patient",)),
    "encounter": ("encounter", ENCOUNTER_TYPES),
    "author": ("author", AUTHOR_TYPES),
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
    return exists(select(literal(1)).where(model.request_group_pk == C.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.request_group_pk == C.id, *conditions)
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
    return C.request_group_id == int(token.code)


def _enum_match(column, enum, system: str):
    """A `code` with a required binding: `code` or `system|code`; another system or `|code` (no
    system) never matches; an unknown code matches nothing (rather than failing the Postgres
    enum cast). `:not` negates."""

    def match(value, modifier, ctx):
        token = parse_token(value)
        if token.system is not None and token.system != system:
            condition = false()
        elif token.code is None:
            condition = column.is_not(None)
        else:
            try:
                condition = column == enum(token.code)
            except ValueError:
                condition = false()
        if modifier == "not":
            return or_(column.is_(None), not_(condition))
        return condition

    return match


def _authored_match(value, modifier, ctx):
    return period_match(C.authored_start, C.authored_end, value)


def _group_identifier_match(value, modifier, ctx):
    condition = token_match(C.group_identifier_system, C.group_identifier_value, value)
    if modifier == "not":
        return or_(C.group_identifier_value.is_(None), not_(condition))
    return condition


def _uri_match(value, modifier, ctx):
    return _exists(_U, uri_match(_U.uri, value, modifier))


# -- identifier and tokens ------------------------------------------------------------------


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


def _column_ref(prefix: str, targets: tuple[str, ...], narrowed: str | None = None):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the row.
    `narrowed` restricts it to one type (`patient` is `subject` resolved to a Patient)."""
    ref, type_, id_ = (
        getattr(C, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(C, f"{prefix}_identifier_system"),
        getattr(C, f"{prefix}_identifier_value"),
    )
    # `is_not(None)` keeps `NOT present` (`:missing=true`) from going NULL for a row whose
    # reference has no resolved type (a logical, identifier-only reference).
    type_filter = (type_.is_not(None), type_ == narrowed) if narrowed else ()

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return and_(
                token_condition(ident_system, ident_value, parse_token(value)),
                *type_filter,
            )
        return reference_match(type_, id_, ref, value, modifier, ctx, targets, str)

    def present(ctx):
        return and_(or_(ref.is_not(None), ident_value.is_not(None)), *type_filter)

    def chain(target, inner, ctx):
        return and_(type_ == target, id_.in_(_referenced(target, inner, ctx)))

    return match, present, chain, lambda: id_


def _table_ref(param: str):
    """(match, present, chain, sort) for a repeating reference held in RequestGroupReference
    rows."""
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


def _canonical_param():
    """`instantiates-canonical`: the values are canonical URLs, optionally versioned
    (`url|1.0`). R4 names no target type for them, so a search value matches the stored string:
    one equal to it, or, when the value has no version, a stored version of it."""
    param = "instantiates-canonical"

    def match(value, modifier, ctx):
        wanted = unescape(value)
        conditions = [_R.reference_reference == wanted]
        if "|" not in wanted:
            conditions.append(
                _R.reference_reference.like(like_escape(wanted) + "|%", escape="\\")
            )
        return _exists(_R, _R.param == param, or_(*conditions))

    def present(ctx):
        return _exists(_R, _R.param == param)

    return (
        match,
        present,
        lambda: _child_sort(_R.reference_reference, _R, _R.param == param),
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
        ids = select(_R.reference_id).where(
            _R.request_group_pk.in_({i.id for i in items}),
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


def revinclude_request_groups(param: str, resource_type: str, key):
    """_revinclude=RequestGroup:<param>, for a parameter held in columns or in
    RequestGroupReference rows."""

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
                select(_R.request_group_pk).where(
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
    """How the search engine identifies and renders RequestGroup rows."""
    from app.fhir.mappers.request_group import to_fhir_request_group
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "RequestGroup",
            lambda i: i.request_group_id,
            to_fhir_request_group,
            "request-groups",
        )
    )


# -- registry ------------------------------------------------------------------------------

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

# reference parameter -> (description, example)
_REFERENCE_DOCS = {
    "author": ("The author of the request group", "Practitioner/30001"),
    "encounter": ("The encounter the request group applies to", "20001"),
    "participant": (
        "The participant in the requests in the group",
        "Practitioner/30001",
    ),
    "patient": ("The identity of a patient to search for request groups", "10001"),
    "subject": ("The subject that the request group is about", "Patient/10001"),
}


@cache
def request_group_search() -> SearchRegistry:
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

    column_expressions = {
        "subject": "RequestGroup.subject",
        "patient": "RequestGroup.subject.where(resolve() is Patient)",
        "encounter": "RequestGroup.encounter",
        "author": "RequestGroup.author",
    }

    canonical_match, canonical_present, canonical_sort = _canonical_param()

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public request group id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.request_group_id,
            example="800000",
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
            "authored",
            "date",
            "The date the request group was authored",
            "RequestGroup.authoredOn",
            _authored_match,
            lambda ctx: or_(C.authored_start.is_not(None), C.authored_end.is_not(None)),
            sort=lambda: C.authored_start,
            example="ge2026-01-01",
        ),
        token(
            "code",
            "The code of the request group",
            "RequestGroup.code",
            "http://snomed.info/sct|49062001",
        ),
        SearchParam(
            "group-identifier",
            "token",
            "The group identifier for the request group",
            "RequestGroup.groupIdentifier",
            _group_identifier_match,
            lambda ctx: C.group_identifier_value.is_not(None),
            _CODE,
            sort=lambda: C.group_identifier_value,
            example="https://fhir-server.dev/fhir/identifier-system/requisition|RQ-1",
        ),
        SearchParam(
            "identifier",
            "token",
            "External identifiers for the request group",
            "RequestGroup.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/request-group|RG-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        SearchParam(
            "instantiates-canonical",
            "reference",
            "Instantiates FHIR protocol or definition (a canonical URL)",
            "RequestGroup.instantiatesCanonical",
            canonical_match,
            canonical_present,
            frozenset({"missing"}),
            targets=REFERENCE_TYPES["instantiates-canonical"],
            sort=canonical_sort,
            example="https://fhir-server.dev/fhir/PlanDefinition/sepsis-bundle",
        ),
        SearchParam(
            "instantiates-uri",
            "uri",
            "Instantiates external protocol or definition",
            "RequestGroup.instantiatesUri",
            _uri_match,
            lambda ctx: _exists(_U),
            frozenset({"above", "below", "missing"}),
            sort=lambda: _child_sort(_U.uri, _U),
            example="https://fhir-server.dev/protocols/sepsis",
            modifier_docs={
                "below": "`:below` — stored URIs that start with the value.",
                "above": "`:above` — stored URIs that are a prefix of the value.",
            },
        ),
        SearchParam(
            "intent",
            "token",
            "proposal | plan | directive | order | original-order | reflex-order | filler-order | instance-order | option "
            f"(system {_INTENT_SYSTEM})",
            "RequestGroup.intent",
            _enum_match(C.intent, RequestGroupIntent, _INTENT_SYSTEM),
            lambda ctx: C.intent.is_not(None),
            _CODE,
            sort=lambda: C.intent,
            example="order",
        ),
        SearchParam(
            "priority",
            "token",
            f"routine | urgent | asap | stat (system {_PRIORITY_SYSTEM})",
            "RequestGroup.priority",
            _enum_match(C.priority, RequestGroupPriority, _PRIORITY_SYSTEM),
            lambda ctx: C.priority.is_not(None),
            _CODE,
            sort=lambda: C.priority,
            example="urgent",
        ),
        SearchParam(
            "status",
            "token",
            "draft | active | on-hold | revoked | completed | entered-in-error | unknown "
            f"(system {_STATUS_SYSTEM})",
            "RequestGroup.status",
            _enum_match(C.status, RequestGroupStatus, _STATUS_SYSTEM),
            lambda ctx: C.status.is_not(None),
            _CODE,
            sort=lambda: C.status,
            example="active",
        ),
        *(
            reference(
                name,
                column_expressions[name],
                _column_ref(
                    prefix, targets, narrowed="Patient" if name == "patient" else None
                ),
                targets,
            )
            for name, (prefix, targets) in _COLUMNS.items()
        ),
        *(
            reference(
                name,
                f"RequestGroup.{element}",
                _table_ref(name),
                REFERENCE_TYPES[name],
            )
            for name, element in REFERENCE_PARAMS.items()
        ),
    ]

    return SearchRegistry(
        resource_type="RequestGroup",
        params={p.name: p for p in params},
        # Σ elements in the R4 RequestGroup definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"identifier", "instantiatesCanonical", "instantiatesUri"}
            | {"groupIdentifier", "status", "intent", "priority", "code"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"status", "intent"}),
        includes=(
            *(
                IncludeTarget("RequestGroup", name, t, _include_column(prefix, t))
                for name, (prefix, targets) in _COLUMNS.items()
                for t in targets
                if t in _MODELED
            ),
            *(
                IncludeTarget("RequestGroup", name, t, _include_table(name, t))
                for name in REFERENCE_PARAMS
                for t in REFERENCE_TYPES[name]
                if t in _MODELED
            ),
        ),
        # A CarePlan activity can name a request group.
        revincludes=activity_care_plan_revincludes(
            "RequestGroup", lambda x: x.request_group_id
        ),
        default_sort=lambda: [C.request_group_id.desc()],
    )
