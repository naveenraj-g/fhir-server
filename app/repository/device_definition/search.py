"""
FHIR R4 DeviceDefinition search parameters
(https://www.hl7.org/fhir/R4/devicedefinition.html#search) plus the common `_id` /
`_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`, `_include` /
`_revinclude`, and the OpenAPI docs all come from device_definition_search() below.

R4 defines three: `identifier`, `type` and `parent` (the `parentDevice` reference, to another
DeviceDefinition). Each parameter's SQL reads only the search index (DeviceDefinitionModel's
columns and child tables, see its docstring) - never `content`.
"""

from __future__ import annotations

import importlib
from functools import cache

from sqlalchemy import and_, exists, false, func, literal, or_, select, true

from app.fhir.search import IncludeTarget, MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import (
    coded_token_match,
    date_match,
    reference_match,
    token_condition,
    token_match,
    token_text_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.device_definition import (
    PARENT_TYPES,
    DeviceDefinitionIdentifier,
    DeviceDefinitionModel,
    DeviceDefinitionType,
)
from app.repository._charge_item_definition_revinclude import (
    instance_charge_item_definition_revincludes,
)
from app.repository._device_definition_revinclude import device_definition_revincludes
from app.repository._search_targets import MODELED

C = DeviceDefinitionModel
_I = DeviceDefinitionIdentifier
_Ty = DeviceDefinitionType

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
        select(literal(1)).where(model.device_definition_pk == C.id, *conditions)
    )


def _child_sort(column, model, *conditions):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return (
            select(fn(column))
            .where(model.device_definition_pk == C.id, *conditions)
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
    return C.device_definition_id == int(token.code)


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
        _Ty,
        coded_token_match(
            _Ty.system, _Ty.code, value, modifier, (_Ty.text_norm, _Ty.display_norm)
        ),
    )


# -- parent --------------------------------------------------------------------------------


def _parent_match(value, modifier, ctx):
    if modifier == "identifier":
        return token_condition(
            C.parent_identifier_system, C.parent_identifier_value, parse_token(value)
        )
    return reference_match(
        C.parent_type,
        C.parent_id,
        C.parent_reference,
        value,
        modifier,
        ctx,
        PARENT_TYPES,
        str,
    )


def _parent_present(ctx):
    return or_(C.parent_reference.is_not(None), C.parent_identifier_value.is_not(None))


def _parent_chain(target, inner, ctx):
    return and_(
        C.parent_type == target, C.parent_id.in_(_referenced(target, inner, ctx))
    )


# -- _include / _revinclude ----------------------------------------------------------------


async def _fetch(session, stmt) -> list:
    return list((await session.execute(stmt)).scalars().all())


def _include_parent(resource_type: str):
    async def fetch(session, ctx, definitions):
        ids = {
            d.parent_id
            for d in definitions
            if d.parent_type == resource_type and d.parent_id
        }
        if not ids:
            return []
        model, id_col = _model(resource_type)
        return await _fetch(
            session,
            select(model).where(model.tenant_id == ctx.tenant_id, id_col.in_(ids)),
        )

    return fetch


def revinclude_device_definitions(param: str, resource_type: str, key):
    """_revinclude=DeviceDefinition:parent - the definitions whose `parentDevice` names one of
    the matched rows."""

    async def fetch(session, ctx, rows):
        ids = {key(r) for r in rows}
        condition = and_(C.parent_type == resource_type, C.parent_id.in_(ids))
        return await _fetch(
            session, select(C).where(C.tenant_id == ctx.tenant_id, condition)
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders DeviceDefinition rows."""
    from app.fhir.mappers.device_definition import to_fhir_device_definition
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "DeviceDefinition",
            lambda d: d.device_definition_id,
            to_fhir_device_definition,
            "device-definitions",
        )
    )


# -- registry ------------------------------------------------------------------------------

_TOKEN = frozenset({"text", "not", "in", "not-in", "above", "below", "missing"})
_IDENTIFIER = frozenset({"text", "not", "of-type", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}
_IDENTIFIER_TEXT_DOC = {
    "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
}


@cache
def device_definition_search() -> SearchRegistry:
    _register_kind()

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public device definition id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: C.device_definition_id,
            example="970000",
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
            "The identifier of the component",
            "DeviceDefinition.identifier",
            _identifier_match,
            _identifier_present,
            _IDENTIFIER,
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/device-definition|DD-1",
            modifier_docs=_IDENTIFIER_TEXT_DOC,
        ),
        SearchParam(
            "parent",
            "reference",
            "A parent device definition if the device is a part of another",
            "DeviceDefinition.parentDevice",
            _parent_match,
            _parent_present,
            _REFERENCE,
            targets=PARENT_TYPES,
            chain=_parent_chain,
            chain_targets={t: _registry_of(t) for t in PARENT_TYPES if t in _MODELED},
            sort=lambda: C.parent_id,
            example="970000",
            modifier_docs=_IDENTIFIER_DOC,
        ),
        SearchParam(
            "type",
            "token",
            "The device component type",
            "DeviceDefinition.type",
            _type_match,
            lambda ctx: _exists(_Ty),
            _TOKEN,
            sort=lambda: _child_sort(_Ty.code, _Ty),
            example="https://fhir-server.dev/fhir/CodeSystem/device-kind|infusion-pump",
        ),
    ]

    return SearchRegistry(
        resource_type="DeviceDefinition",
        params={p.name: p for p in params},
        # Σ elements in the R4 DeviceDefinition definition (beyond id/meta/implicitRules).
        summary_elements=frozenset({"safety", "parentDevice"}),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements. None.
        mandatory_elements=frozenset(),
        includes=tuple(
            IncludeTarget("DeviceDefinition", "parent", t, _include_parent(t))
            for t in PARENT_TYPES
            if t in _MODELED
        ),
        revincludes=(
            # a DeviceDefinition that is part of another points back at it ...
            *device_definition_revincludes(
                ("parent",),
                "DeviceDefinition",
                lambda x: x.device_definition_id,
            ),
            # ... and a ChargeItemDefinition's `instance` can name one
            *instance_charge_item_definition_revincludes(
                "DeviceDefinition", lambda x: x.device_definition_id
            ),
        ),
        default_sort=lambda: [C.device_definition_id.desc()],
    )
