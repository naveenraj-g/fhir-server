"""
FHIR R4 MessageHeader search parameters
(https://www.hl7.org/fhir/R4/messageheader.html#search) plus the common `_id` /
`_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`, `_include` /
`_revinclude`, and the OpenAPI docs all come from message_header_search() below.

Each parameter's SQL reads only the search index (MessageHeaderModel's columns and child
tables, see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, not_, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import (
    date_match,
    reference_match,
    string_match,
    token_condition,
    token_match,
    uri_match,
)
from app.fhir.search.values import parse_token
from app.models.message_header import (
    AUTHOR_TYPES,
    RECEIVER_TYPES,
    SENDER_TYPES,
    TARGET_TYPES,
    MessageHeaderDestination,
    MessageHeaderFocus,
    MessageHeaderModel,
    MessageHeaderResponseCode,
)
from app.models.shared.resource_types import ANY_RESOURCE_TYPES
from app.repository._search_targets import MODELED

H = MessageHeaderModel
_D = MessageHeaderDestination
_F = MessageHeaderFocus
_RESPONSE_SYSTEM = "http://hl7.org/fhir/response-code"

# search parameter -> (column prefix, target types) of a reference held on the row
_COLUMNS = {
    "sender": ("sender", SENDER_TYPES),
    "responsible": ("responsible", SENDER_TYPES),
    "enterer": ("enterer", AUTHOR_TYPES),
    "author": ("author", AUTHOR_TYPES),
}
# search parameter -> (column prefix on MessageHeaderDestination, target types)
_DESTINATION = {
    "receiver": ("receiver", RECEIVER_TYPES),
    "target": ("target", TARGET_TYPES),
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
        select(literal(1)).where(model.message_header_pk == H.id, *conditions)
    )


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.message_header_pk == H.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(H.updated_at, H.created_at)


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
    return H.message_header_id == int(token.code)


def _code_match(value, modifier, ctx):
    """`response.code`, a `code` with a required binding: `code` or `system|code`; another
    system or `|code` (no system) never matches; an unknown code matches nothing (rather than
    failing the Postgres enum cast). `:not` negates."""
    token = parse_token(value)
    if token.system is not None and token.system != _RESPONSE_SYSTEM:
        condition = false()
    elif token.code is None:
        condition = H.response_code.is_not(None)
    else:
        try:
            condition = H.response_code == MessageHeaderResponseCode(token.code)
        except ValueError:
            condition = false()
    if modifier == "not":
        return or_(H.response_code.is_(None), not_(condition))
    return condition


def _event_match(value, modifier, ctx):
    """`event[x]` is a Coding or a uri: `system|code` matches a Coding, a bare `code` any
    system, and a uri is the code with no system."""
    condition = token_match(H.event_system, H.event_code, value)
    if modifier == "not":
        return or_(H.event_code.is_(None), not_(condition))
    return condition


def _response_id_match(value, modifier, ctx):
    """`response.identifier` is an id (a plain string): the code only, so a `system|code` value
    never matches."""
    token = parse_token(value)
    if token.system is not None or token.code is None:
        condition = false()
    else:
        condition = H.response_identifier == token.code
    if modifier == "not":
        return or_(H.response_identifier.is_(None), not_(condition))
    return condition


# -- references ----------------------------------------------------------------------------


def _column_ref(prefix: str, targets: tuple[str, ...]):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the row."""
    ref, type_, id_ = (
        getattr(H, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(H, f"{prefix}_identifier_system"),
        getattr(H, f"{prefix}_identifier_value"),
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


def _destination_ref(prefix: str, targets: tuple[str, ...]):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns of
    MessageHeaderDestination rows."""
    ref, type_, id_ = (
        getattr(_D, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(_D, f"{prefix}_identifier_system"),
        getattr(_D, f"{prefix}_identifier_value"),
    )

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return _exists(
                _D, token_condition(ident_system, ident_value, parse_token(value))
            )
        return _exists(
            _D, reference_match(type_, id_, ref, value, modifier, ctx, targets, str)
        )

    def present(ctx):
        return _exists(_D, or_(ref.is_not(None), ident_value.is_not(None)))

    def chain(target, inner, ctx):
        return _exists(_D, type_ == target, id_.in_(_referenced(target, inner, ctx)))

    return match, present, chain, lambda: _child_sort(id_, _D)


def _focus_ref():
    """(match, present, chain, sort) for `focus`, held in MessageHeaderFocus rows
    (Reference(Any))."""

    def match(value, modifier, ctx):
        if modifier == "identifier":
            return _exists(
                _F,
                token_condition(
                    _F.reference_identifier_system,
                    _F.reference_identifier_value,
                    parse_token(value),
                ),
            )
        return _exists(
            _F,
            reference_match(
                _F.reference_type,
                _F.reference_id,
                _F.reference_reference,
                value,
                modifier,
                ctx,
                ANY_RESOURCE_TYPES,
                str,
            ),
        )

    def present(ctx):
        return _exists(
            _F,
            or_(
                _F.reference_reference.is_not(None),
                _F.reference_identifier_value.is_not(None),
            ),
        )

    def chain(target, inner, ctx):
        return _exists(
            _F,
            _F.reference_type == target,
            _F.reference_id.in_(_referenced(target, inner, ctx)),
        )

    return match, present, chain, lambda: _child_sort(_F.reference_id, _F)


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


def _include_child(model, prefix: str, resource_type: str):
    """_include of a reference held in a child table: `{prefix}_type` / `{prefix}_id` columns
    of MessageHeaderDestination, or `reference_type` / `reference_id` of MessageHeaderFocus."""
    type_col = getattr(model, f"{prefix}type" if prefix else "reference_type")
    id_col = getattr(model, f"{prefix}id" if prefix else "reference_id")

    async def fetch(session, ctx, items):
        ids = select(id_col).where(
            model.message_header_pk.in_({i.id for i in items}),
            type_col == resource_type,
            id_col.is_not(None),
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars().all()),
        )

    return fetch


def revinclude_message_headers(param: str, resource_type: str, key):
    """_revinclude=MessageHeader:<param>, for a parameter held on the row or on a destination."""

    async def fetch(session, ctx, rows):
        ids = {key(r) for r in rows}
        if param in _COLUMNS:
            prefix = _COLUMNS[param][0]
            condition = and_(
                getattr(H, f"{prefix}_type") == resource_type,
                getattr(H, f"{prefix}_id").in_(ids),
            )
        else:
            prefix = _DESTINATION[param][0]
            condition = H.id.in_(
                select(_D.message_header_pk).where(
                    getattr(_D, f"{prefix}_type") == resource_type,
                    getattr(_D, f"{prefix}_id").in_(ids),
                )
            )
        return await _fetch(
            session, select(H).where(H.tenant_id == ctx.tenant_id, condition)
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders MessageHeader rows."""
    from app.fhir.mappers.message_header import to_fhir_message_header
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "MessageHeader",
            lambda h: h.message_header_id,
            to_fhir_message_header,
            "message-headers",
        )
    )


# -- registry ------------------------------------------------------------------------------

_CODE = frozenset({"not", "missing"})
_STRING = frozenset({"exact", "contains", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
_URI_DOC = {
    "below": "`:below` — stored URLs that start with the value.",
    "above": "`:above` — stored URLs that are a prefix of the value.",
}

# reference parameter -> (description, expression, example)
_REFERENCE_DOCS = {
    "author": (
        "The source of the decision",
        "MessageHeader.author",
        "Practitioner/30001",
    ),
    "enterer": (
        "The source of the data entry",
        "MessageHeader.enterer",
        "Practitioner/30001",
    ),
    "focus": (
        "The actual content of the message",
        "MessageHeader.focus",
        "Patient/10001",
    ),
    "receiver": (
        'Intended "real-world" recipient for the data',
        "MessageHeader.destination.receiver",
        "Organization/190000",
    ),
    "responsible": (
        "Final responsibility for event",
        "MessageHeader.responsible",
        "Organization/190000",
    ),
    "sender": (
        "Real world sender of the message",
        "MessageHeader.sender",
        "Organization/190000",
    ),
    "target": (
        "Particular delivery destination within the destination",
        "MessageHeader.destination.target",
        "630000",
    ),
}


@cache
def message_header_search() -> SearchRegistry:
    _register_kind()

    def reference(name, parts, targets):
        match, present, chain, sort = parts
        description, expression, example = _REFERENCE_DOCS[name]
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

    def child_string(name, description, expression, model, raw, norm, example):
        return SearchParam(
            name,
            "string",
            description,
            expression,
            lambda v, m, ctx: _exists(model, string_match(raw, norm, v, m)),
            lambda ctx: _exists(model, raw.is_not(None)),
            _STRING,
            sort=lambda: _child_sort(norm, model),
            example=example,
        )

    references = {
        **{n: (_column_ref(p, t), t) for n, (p, t) in _COLUMNS.items()},
        **{n: (_destination_ref(p, t), t) for n, (p, t) in _DESTINATION.items()},
        "focus": (_focus_ref(), ANY_RESOURCE_TYPES),
    }

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public message header id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: H.message_header_id,
            example="920000",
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
            "code",
            "token",
            f"ok | transient-error | fatal-error (system {_RESPONSE_SYSTEM})",
            "MessageHeader.response.code",
            _code_match,
            lambda ctx: H.response_code.is_not(None),
            _CODE,
            sort=lambda: H.response_code,
            example="ok",
        ),
        child_string(
            "destination",
            "Name of system",
            "MessageHeader.destination.name",
            _D,
            _D.name,
            _D.name_norm,
            "Example receiver",
        ),
        SearchParam(
            "destination-uri",
            "uri",
            "Actual destination address or id",
            "MessageHeader.destination.endpoint",
            lambda v, m, ctx: _exists(_D, uri_match(_D.endpoint, v, m)),
            lambda ctx: _exists(_D, _D.endpoint.is_not(None)),
            frozenset({"above", "below", "missing"}),
            sort=lambda: _child_sort(_D.endpoint, _D),
            example="https://fhir-server.dev/receive",
            modifier_docs=_URI_DOC,
        ),
        SearchParam(
            "event",
            "token",
            "Code for the event this message represents or link to event definition "
            "(`system|code` for a Coding; a uri is matched as the code)",
            "MessageHeader.event",
            _event_match,
            lambda ctx: H.event_code.is_not(None),
            _CODE,
            sort=lambda: H.event_code,
            example="http://terminology.hl7.org/CodeSystem/message-events|admin-notify",
        ),
        SearchParam(
            "response-id",
            "token",
            "Id of original message",
            "MessageHeader.response.identifier",
            _response_id_match,
            lambda ctx: H.response_identifier.is_not(None),
            _CODE,
            sort=lambda: H.response_identifier,
            example="msg-1",
        ),
        SearchParam(
            "source",
            "string",
            "Name of system",
            "MessageHeader.source.name",
            lambda v, m, ctx: string_match(H.source_name, H.source_name_norm, v, m),
            lambda ctx: H.source_name.is_not(None),
            _STRING,
            sort=lambda: H.source_name_norm,
            example="Example sender",
        ),
        SearchParam(
            "source-uri",
            "uri",
            "Actual message source address or id",
            "MessageHeader.source.endpoint",
            lambda v, m, ctx: uri_match(H.source_endpoint, v, m),
            lambda ctx: H.source_endpoint.is_not(None),
            frozenset({"above", "below", "missing"}),
            sort=lambda: H.source_endpoint,
            example="https://fhir-server.dev/send",
            modifier_docs=_URI_DOC,
        ),
        *(
            reference(name, parts, targets)
            for name, (parts, targets) in references.items()
        ),
    ]

    return SearchRegistry(
        resource_type="MessageHeader",
        params={p.name: p for p in params},
        # Σ elements in the R4 MessageHeader definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"event[x]", "destination", "sender", "enterer", "author", "source"}
            | {"responsible", "reason", "response", "focus", "definition"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"event[x]", "source"}),
        includes=(
            *(
                IncludeTarget("MessageHeader", name, t, _include_column(prefix, t))
                for name, (prefix, targets) in _COLUMNS.items()
                for t in targets
                if t in _MODELED
            ),
            *(
                IncludeTarget(
                    "MessageHeader", name, t, _include_child(_D, f"{prefix}_", t)
                )
                for name, (prefix, targets) in _DESTINATION.items()
                for t in targets
                if t in _MODELED
            ),
            *(
                IncludeTarget("MessageHeader", "focus", t, _include_child(_F, "", t))
                for t in ANY_RESOURCE_TYPES
                if t in _MODELED
            ),
        ),
        # Nothing points at a MessageHeader through an R4 search parameter apart from the
        # Bundle `message` parameter (Bundle is not built).
        revincludes=(),
        default_sort=lambda: [H.message_header_id.desc()],
    )
