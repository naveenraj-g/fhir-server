"""
FHIR R4 DocumentManifest search parameters
(https://www.hl7.org/fhir/R4/documentmanifest.html#search) plus the common `_id` /
`_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`, `_include` /
`_revinclude`, and the OpenAPI docs all come from document_manifest_search() below. Same
arrangement as app.repository.composition.search (shared identifier, token and reference
tables, Reference(Any)).

Each parameter's SQL reads only the search index (DocumentManifestModel's columns and child
tables, see its docstring) - never `content`.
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
    uri_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.document_manifest import (
    AUTHOR_TYPES,
    ITEM_TYPES,
    RECIPIENT_TYPES,
    RELATED_REF_TYPES,
    SUBJECT_TYPES,
    DocumentManifestIdentifier,
    DocumentManifestModel,
    DocumentManifestReference,
    DocumentManifestStatus,
    DocumentManifestToken,
)
from app.repository._search_targets import MODELED

D = DocumentManifestModel
_I = DocumentManifestIdentifier
_Tk = DocumentManifestToken
_R = DocumentManifestReference
_STATUS_SYSTEM = "http://hl7.org/fhir/document-reference-status"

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
        select(literal(1)).where(model.document_manifest_pk == D.id, *conditions)
    )


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.document_manifest_pk == D.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(D.updated_at, D.created_at)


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
    return D.document_manifest_id == int(token.code)


def _status_match(value, modifier, ctx):
    """`status`, a `code` with a required binding: `code` or `system|code`; another system or
    `|code` (no system) never matches; an unknown code matches nothing (rather than failing the
    Postgres enum cast)."""
    token = parse_token(value)
    if token.system is not None and token.system != _STATUS_SYSTEM:
        return false()
    if token.code is None:
        return D.status.is_not(None)
    try:
        return D.status == DocumentManifestStatus(token.code)
    except ValueError:
        return false()


def _created_match(value, modifier, ctx):
    return period_match(D.created_start, D.created_end, value)


def _description_match(value, modifier, ctx):
    return string_match(D.description, D.description_norm, value, modifier)


# -- tokens in child tables ----------------------------------------------------------------


def _identifier_like(param: str):
    """(match, present, sort) for the identifier rows of one `param`."""
    conditions = (_I.param == param,)

    def match(value, modifier, ctx):
        if modifier == "text":
            return _exists(
                _I,
                *conditions,
                token_text_match((_I.type_text_norm, _I.type_display_norm), value),
            )
        if modifier == "of-type":
            wanted_system, wanted_code, wanted = parse_of_type(value)
            return _exists(
                _I,
                *conditions,
                _I.type_system == wanted_system,
                _I.type_code == wanted_code,
                _I.value == wanted,
            )
        return _exists(_I, *conditions, token_match(_I.system, _I.value, value))

    def present(ctx):
        return _exists(
            _I, *conditions, or_(_I.value.is_not(None), _I.system.is_not(None))
        )

    return match, present, lambda: _child_sort(_I.value, _I, *conditions)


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


def _child_reference(model, targets: tuple[str, ...], *filters):
    """(match, present, chain, sort) for a Reference held in rows of `model` (`reference_*`
    columns) selected by `filters`."""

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


def _column_ref(prefix: str, targets: tuple[str, ...], narrowed: str | None = None):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the
    document manifest row. `narrowed` restricts it to one type (`patient` is `subject` resolved
    to a Patient)."""
    ref, type_, id_ = (
        getattr(D, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(D, f"{prefix}_identifier_system"),
        getattr(D, f"{prefix}_identifier_value"),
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
    async def fetch(session, ctx, manifests):
        type_, id_ = f"{prefix}_type", f"{prefix}_id"
        ids = {
            getattr(m, id_)
            for m in manifests
            if getattr(m, type_) == resource_type and getattr(m, id_)
        }
        return await _load(session, ctx, resource_type, ids)

    return fetch


def _include_child(model, resource_type: str, *filters):
    async def fetch(session, ctx, manifests):
        ids = select(model.reference_id).where(
            model.document_manifest_pk.in_({m.id for m in manifests}),
            model.reference_type == resource_type,
            model.reference_id.is_not(None),
            *filters,
        )
        return await _load(
            session,
            ctx,
            resource_type,
            set((await session.execute(ids)).scalars().all()),
        )

    return fetch


def revinclude_document_manifests_via_column(prefix: str, resource_type: str, key):
    """_revinclude=DocumentManifest:subject / :patient."""

    async def fetch(session, ctx, rows):
        type_, id_ = getattr(D, f"{prefix}_type"), getattr(D, f"{prefix}_id")
        return await _fetch(
            session,
            select(D).where(
                D.tenant_id == ctx.tenant_id,
                type_ == resource_type,
                id_.in_({key(r) for r in rows}),
            ),
        )

    return fetch


def revinclude_document_manifests_via_reference(param: str, resource_type: str, key):
    """_revinclude=DocumentManifest:author / :recipient."""

    async def fetch(session, ctx, rows):
        pks = select(_R.document_manifest_pk).where(
            _R.param == param,
            _R.reference_type == resource_type,
            _R.reference_id.in_({key(r) for r in rows}),
        )
        return await _fetch(
            session, select(D).where(D.tenant_id == ctx.tenant_id, D.id.in_(pks))
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders DocumentManifest rows."""
    from app.fhir.mappers.document_manifest import to_fhir_document_manifest
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "DocumentManifest",
            lambda m: m.document_manifest_id,
            to_fhir_document_manifest,
            "document-manifests",
        )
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
_URI_DOC = {
    "below": "`:below` — stored URLs that start with the value.",
    "above": "`:above` — stored URLs that are a prefix of the value.",
}


@cache
def document_manifest_search() -> SearchRegistry:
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

    def identifier(name, description, expression, example):
        match, present, sort = _identifier_like(name)
        return SearchParam(
            name,
            "token",
            description,
            expression,
            match,
            present,
            _IDENTIFIER,
            sort=sort,
            example=example,
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        )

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

    def table(param, targets):
        return _child_reference(_R, targets, _R.param == param)

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public document manifest id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: D.document_manifest_id,
            example="930000",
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
            "author",
            "Who and/or what authored the DocumentManifest",
            "DocumentManifest.author",
            table("author", AUTHOR_TYPES),
            AUTHOR_TYPES,
            "Practitioner/30001",
        ),
        SearchParam(
            "created",
            "date",
            "When this document manifest created",
            "DocumentManifest.created",
            _created_match,
            lambda ctx: D.created_start.is_not(None),
            sort=lambda: D.created_start,
            example="ge2026-01-01",
        ),
        SearchParam(
            "description",
            "string",
            "Human-readable description (title)",
            "DocumentManifest.description",
            _description_match,
            lambda ctx: D.description.is_not(None),
            _STRING,
            sort=lambda: D.description_norm,
            example="Discharge documents",
        ),
        identifier(
            "identifier",
            "Unique Identifier for the set of documents",
            "DocumentManifest.masterIdentifier | DocumentManifest.identifier",
            "https://fhir-server.dev/fhir/identifier-system/document-manifest|DM-1",
        ),
        reference(
            "item",
            "Items in manifest",
            "DocumentManifest.content",
            table("item", ITEM_TYPES),
            ITEM_TYPES,
            "DocumentReference/320001",
        ),
        reference(
            "patient",
            "The subject of the set of documents",
            "DocumentManifest.subject.where(resolve() is Patient)",
            _column_ref("subject", ("Patient",), narrowed="Patient"),
            ("Patient",),
            "10001",
        ),
        reference(
            "recipient",
            "Intended to get notified about this set of documents",
            "DocumentManifest.recipient",
            table("recipient", RECIPIENT_TYPES),
            RECIPIENT_TYPES,
            "Organization/190000",
        ),
        identifier(
            "related-id",
            "Identifiers of things that are related",
            "DocumentManifest.related.identifier",
            "https://fhir-server.dev/fhir/identifier-system/document-manifest|DM-0",
        ),
        reference(
            "related-ref",
            "Related Resource",
            "DocumentManifest.related.ref",
            table("related-ref", RELATED_REF_TYPES),
            RELATED_REF_TYPES,
            "Observation/160001",
        ),
        SearchParam(
            "source",
            "uri",
            "The source system/application/software",
            "DocumentManifest.source",
            lambda v, m, ctx: uri_match(D.source, v, m),
            lambda ctx: D.source.is_not(None),
            frozenset({"above", "below", "missing"}),
            sort=lambda: D.source,
            example="https://fhir-server.dev/source",
            modifier_docs=_URI_DOC,
        ),
        SearchParam(
            "status",
            "token",
            f"current | superseded | entered-in-error (system {_STATUS_SYSTEM})",
            "DocumentManifest.status",
            _status_match,
            lambda ctx: D.status.is_not(None),
            _CODE,
            sort=lambda: D.status,
            example="current",
        ),
        reference(
            "subject",
            "The subject of the set of documents",
            "DocumentManifest.subject",
            _column_ref("subject", SUBJECT_TYPES),
            SUBJECT_TYPES,
            "Patient/10001",
        ),
        token(
            "type",
            "Kind of document set",
            "DocumentManifest.type",
            "http://terminology.hl7.org/CodeSystem/v3-ActCode|LABS",
        ),
    ]

    def column_includes(name, prefix, targets):
        return tuple(
            IncludeTarget("DocumentManifest", name, t, _include_column(prefix, t))
            for t in targets
            if t in _MODELED
        )

    def table_includes(name, targets):
        return tuple(
            IncludeTarget(
                "DocumentManifest", name, t, _include_child(_R, t, _R.param == name)
            )
            for t in targets
            if t in _MODELED
        )

    return SearchRegistry(
        resource_type="DocumentManifest",
        params={p.name: p for p in params},
        # Σ elements in the R4 DocumentManifest definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {
                "masterIdentifier",
                "identifier",
                "status",
                "type",
                "subject",
                "author",
                "description",
                "content",
            }
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"status", "content"}),
        includes=(
            *column_includes("patient", "subject", ("Patient",)),
            *column_includes("subject", "subject", SUBJECT_TYPES),
            *table_includes("author", AUTHOR_TYPES),
            *table_includes("recipient", RECIPIENT_TYPES),
            *table_includes("item", ITEM_TYPES),
            *table_includes("related-ref", RELATED_REF_TYPES),
        ),
        # Nothing points at a DocumentManifest through an R4 search parameter.
        revincludes=(),
        default_sort=lambda: [D.document_manifest_id.desc()],
    )
