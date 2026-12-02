"""
FHIR R4 ResearchStudy search parameters
(https://www.hl7.org/fhir/R4/researchstudy.html#search) plus the common `_id` /
`_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`, `_include` /
`_revinclude`, and the OpenAPI docs all come from research_study_search() below.

Each parameter's SQL reads only the search index (ResearchStudyModel's columns and child tables,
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
    string_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.research_study import (
    PRINCIPAL_INVESTIGATOR_TYPES,
    REFERENCE_PARAMS,
    SPONSOR_TYPES,
    ResearchStudyIdentifier,
    ResearchStudyModel,
    ResearchStudyReference,
    ResearchStudyStatus,
    ResearchStudyToken,
)
from app.repository._adverse_event_revinclude import adverse_event_revincludes
from app.repository._research_subject_revinclude import research_subject_revincludes
from app.repository._search_targets import MODELED

S = ResearchStudyModel
_I = ResearchStudyIdentifier
_Tk = ResearchStudyToken
_Ref = ResearchStudyReference
_STATUS_SYSTEM = "http://hl7.org/fhir/research-study-status"

# search parameter -> (column prefix, target types) of a reference held on the row
_COLUMNS = {
    "sponsor": ("sponsor", SPONSOR_TYPES),
    "principalinvestigator": ("principal_investigator", PRINCIPAL_INVESTIGATOR_TYPES),
}
# search parameter -> target types of a reference held in ResearchStudyReference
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
    return exists(select(literal(1)).where(model.study_pk == S.id, *conditions))


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.study_pk == S.id, *conditions)
            .scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(S.updated_at, S.created_at)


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
    return S.research_study_id == int(token.code)


def _status_match(value, modifier, ctx):
    """A `code` with a required binding: `code` or `system|code`; another system or `|code` (no
    system) never matches; an unknown code matches nothing (rather than failing the Postgres
    enum cast). `:not` negates."""
    token = parse_token(value)
    if token.system is not None and token.system != _STATUS_SYSTEM:
        condition = false()
    elif token.code is None:
        condition = S.status.is_not(None)
    else:
        try:
            condition = S.status == ResearchStudyStatus(token.code)
        except ValueError:
            condition = false()
    if modifier == "not":
        return or_(S.status.is_(None), not_(condition))
    return condition


def _title_match(value, modifier, ctx):
    return string_match(S.title, S.title_norm, value, modifier)


def _period_match(value, modifier, ctx):
    return period_match(S.period_start, S.period_end, value)


# -- identifier and tokens -----------------------------------------------------------------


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


def _column_ref(prefix: str, targets: tuple[str, ...]):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the row."""
    ref, type_, id_ = (
        getattr(S, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(S, f"{prefix}_identifier_system"),
        getattr(S, f"{prefix}_identifier_value"),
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
    """(match, present, chain, sort) for a Reference held in ResearchStudyReference rows,
    selected by `param`."""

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
            _Ref.study_pk.in_({i.id for i in items}),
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


def revinclude_research_studies(param: str, resource_type: str, key):
    """_revinclude=ResearchStudy:<param>."""

    async def fetch(session, ctx, rows):
        ids = {key(r) for r in rows}
        if param in _COLUMNS:
            prefix = _COLUMNS[param][0]
            condition = and_(
                getattr(S, f"{prefix}_type") == resource_type,
                getattr(S, f"{prefix}_id").in_(ids),
            )
        else:
            condition = S.id.in_(
                select(_Ref.study_pk).where(
                    _Ref.param == param,
                    _Ref.reference_type == resource_type,
                    _Ref.reference_id.in_(ids),
                )
            )
        return await _fetch(
            session, select(S).where(S.tenant_id == ctx.tenant_id, condition)
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders ResearchStudy rows."""
    from app.fhir.mappers.research_study import to_fhir_research_study
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "ResearchStudy",
            lambda s: s.research_study_id,
            to_fhir_research_study,
            "research-studies",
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

# reference parameter -> (description, example)
_REFERENCE_DOCS = {
    "partof": ("Part of larger study", "890000"),
    "principalinvestigator": (
        "Researcher who oversees multiple aspects of the study",
        "Practitioner/30001",
    ),
    "protocol": ("Steps followed in executing study", "420000"),
    "site": ("Facility where study activities are conducted", "230000"),
    "sponsor": (
        "Organization that initiates and is legally responsible for the study",
        "190000",
    ),
}
_EXPRESSIONS = {
    "partof": "ResearchStudy.partOf",
    "principalinvestigator": "ResearchStudy.principalInvestigator",
    "protocol": "ResearchStudy.protocol",
    "site": "ResearchStudy.site",
    "sponsor": "ResearchStudy.sponsor",
}


@cache
def research_study_search() -> SearchRegistry:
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

    def reference(name, parts, targets):
        match, present, chain, sort = parts
        description, example = _REFERENCE_DOCS[name]
        return SearchParam(
            name,
            "reference",
            description,
            _EXPRESSIONS[name],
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

    references = {
        **{name: (_column_ref(prefix, t), t) for name, (prefix, t) in _COLUMNS.items()},
        **{name: (_table_ref(name, t), t) for name, t in _TABLE.items()},
    }

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public research study id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: S.research_study_id,
            example="890000",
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
        token(
            "category",
            "Classifications for the study",
            "ResearchStudy.category",
            "urn:study-category|interventional",
        ),
        SearchParam(
            "date",
            "date",
            "When the study began and ended",
            "ResearchStudy.period",
            _period_match,
            lambda ctx: or_(S.period_start.is_not(None), S.period_end.is_not(None)),
            sort=lambda: S.period_start,
            example="ge2026-01-01",
        ),
        token(
            "focus",
            "Drugs, devices, etc. under study",
            "ResearchStudy.focus",
            "http://snomed.info/sct|387207008",
        ),
        SearchParam(
            "identifier",
            "token",
            "Business Identifier for study",
            "ResearchStudy.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/research-study|RS-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        token(
            "keyword",
            "Used to search for the study",
            "ResearchStudy.keyword",
            "urn:study-keyword|oncology",
        ),
        token(
            "location",
            "Geographic region(s) for study",
            "ResearchStudy.location",
            "urn:iso:std:iso:3166|IN",
        ),
        SearchParam(
            "status",
            "token",
            "active | administratively-completed | approved | closed-to-accrual | "
            "closed-to-accrual-and-intervention | completed | disapproved | in-review | "
            "temporarily-closed-to-accrual | temporarily-closed-to-accrual-and-intervention | "
            f"withdrawn (system {_STATUS_SYSTEM})",
            "ResearchStudy.status",
            _status_match,
            lambda ctx: S.status.is_not(None),
            _CODE,
            sort=lambda: S.status,
            example="active",
        ),
        SearchParam(
            "title",
            "string",
            "Name for this study",
            "ResearchStudy.title",
            _title_match,
            lambda ctx: S.title.is_not(None),
            _STRING,
            sort=lambda: S.title_norm,
            example="Statin outcomes",
        ),
        *(
            reference(name, parts, targets)
            for name, (parts, targets) in references.items()
        ),
    ]

    return SearchRegistry(
        resource_type="ResearchStudy",
        params={p.name: p for p in params},
        # Σ elements in the R4 ResearchStudy definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {
                "identifier",
                "title",
                "protocol",
                "partOf",
                "status",
                "primaryPurposeType",
            }
            | {"phase", "category", "focus", "condition", "contact", "keyword"}
            | {"location", "enrollment", "period", "sponsor", "principalInvestigator"}
            | {"site", "reasonStopped"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"status"}),
        includes=(
            *(
                IncludeTarget("ResearchStudy", name, t, _include_column(prefix, t))
                for name, (prefix, targets_) in _COLUMNS.items()
                for t in targets_
                if t in _MODELED
            ),
            *(
                IncludeTarget("ResearchStudy", name, t, _include_table(name, t))
                for name, targets_ in _TABLE.items()
                for t in targets_
                if t in _MODELED
            ),
        ),
        revincludes=(
            *research_subject_revincludes(
                ("study",), "ResearchStudy", lambda x: x.research_study_id
            ),
            # a study can be part of a larger one
            IncludeTarget(
                "ResearchStudy",
                "partof",
                "ResearchStudy",
                revinclude_research_studies(
                    "partof", "ResearchStudy", lambda s: s.research_study_id
                ),
                reverse=True,
            ),
            # an AdverseEvent names the study its subject is enrolled in
            *adverse_event_revincludes(
                ("study",), "ResearchStudy", lambda s: s.research_study_id
            ),
        ),
        default_sort=lambda: [S.research_study_id.desc()],
    )
