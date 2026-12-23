"""
FHIR R4 Device search parameters (https://www.hl7.org/fhir/R4/device.html#search) plus the
common `_id` / `_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort`,
`_include` / `_revinclude`, and the OpenAPI docs all come from device_search() below. Same
arrangement as app.repository.flag.search (references held as columns).

Each parameter's SQL reads only the search index (DeviceModel's columns and child tables, see
its docstring) - never `content`.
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
    string_match,
    token_condition,
    token_match,
    token_text_match,
    uri_match,
)
from app.fhir.search.values import parse_of_type, parse_token
from app.models.device import (
    LOCATION_TYPES,
    OWNER_TYPES,
    PATIENT_TYPES,
    DeviceIdentifier,
    DeviceModel,
    DeviceName,
    DeviceStatus,
    DeviceType,
    DeviceUdi,
)
from app.repository._account_revinclude import account_revincludes
from app.repository._adverse_event_revinclude import adverse_event_revincludes
from app.repository._appointment_response_revinclude import actor_response_revincludes
from app.repository._appointment_revinclude import participant_revincludes
from app.repository._audit_event_revinclude import audit_event_revincludes
from app.repository._care_plan_revinclude import performer_care_plan_revincludes
from app.repository._charge_item_definition_revinclude import (
    instance_charge_item_definition_revincludes,
)
from app.repository._charge_item_revinclude import charge_item_revincludes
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
from app.repository._detected_issue_revinclude import column_issue_revincludes
from app.repository._device_metric_revinclude import device_metric_revincludes
from app.repository._device_request_revinclude import device_request_revincludes
from app.repository._device_use_statement_revinclude import (
    device_use_statement_revincludes,
)
from app.repository._diagnostic_report_revinclude import subject_report_revincludes
from app.repository._document_manifest_revinclude import (
    column_document_manifest_revincludes,
    reference_document_manifest_revincludes,
)
from app.repository._document_reference_revinclude import (
    column_document_reference_revincludes,
    reference_document_reference_revincludes,
)
from app.repository._explanation_of_benefit_revinclude import (
    explanation_of_benefit_revincludes,
)
from app.repository._flag_revinclude import column_flag_revincludes
from app.repository._group_revinclude import member_group_revincludes
from app.repository._imaging_study_revinclude import imaging_study_revincludes
from app.repository._invoice_revinclude import invoice_revincludes
from app.repository._list_revinclude import column_list_revincludes
from app.repository._measure_report_revinclude import column_measure_report_revincludes
from app.repository._media_revinclude import media_revincludes
from app.repository._medication_administration_revinclude import (
    reference_medication_administration_revincludes,
)
from app.repository._medication_dispense_revinclude import (
    reference_medication_dispense_revincludes,
)
from app.repository._medication_request_revinclude import (
    column_medication_request_revincludes,
)
from app.repository._message_header_revinclude import message_header_revincludes
from app.repository._observation_revinclude import column_observation_revincludes
from app.repository._procedure_revinclude import performer_procedure_revincludes
from app.repository._questionnaire_response_revinclude import (
    column_questionnaire_response_revincludes,
)
from app.repository._request_group_revinclude import request_group_revincludes
from app.repository._risk_assessment_revinclude import column_risk_revincludes
from app.repository._schedule_revinclude import actor_schedule_revincludes
from app.repository._search_targets import MODELED
from app.repository._service_request_revinclude import (
    column_service_request_revincludes,
    performer_service_request_revincludes,
)
from app.repository._specimen_revinclude import column_specimen_revincludes
from app.repository._supply_request_revinclude import supply_request_revincludes
from app.repository._task_revinclude import column_task_revincludes

D = DeviceModel
_I = DeviceIdentifier
_T = DeviceType
_N = DeviceName
_U = DeviceUdi
_STATUS_SYSTEM = "http://hl7.org/fhir/device-status"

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
    return exists(select(literal(1)).where(model.device_pk == D.id, *conditions))


def _child_sort(column, model):
    """_sort key for a parameter held in a child table (several values per resource): its
    smallest value ascending, its largest descending."""

    def agg(fn):
        return select(fn(column)).where(model.device_pk == D.id).scalar_subquery()

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def last_updated():
    return func.coalesce(D.updated_at, D.created_at)


def _referenced(target: str, inner, ctx):
    """ids of `target` rows (same tenant) matching a chained condition. Does not correlate to
    the outer row - it ranges over the referenced resource."""
    model, id_col = _model(target)
    return select(id_col).where(model.tenant_id == ctx.tenant_id, inner).correlate(None)


# -- parameters ----------------------------------------------------------------------------


def _id_match(value, modifier, ctx):
    token = parse_token(value)
    if (
        token.system or not (token.code or "").isdigit()
    ):  # ids are the numeric public id
        return false()
    return D.device_id == int(token.code)


def _status_match(value, modifier, ctx):
    """`status` is a `code` bound to the device-status system: `code` or `system|code`; another
    system or `|code` (no system) never matches; an unknown code matches nothing (rather than
    failing the Postgres enum cast)."""
    token = parse_token(value)
    if token.system is not None and token.system != _STATUS_SYSTEM:
        return false()
    if token.code is None:
        return D.status.is_not(None)
    try:
        return D.status == DeviceStatus(token.code)
    except ValueError:
        return false()


def _manufacturer_match(value, modifier, ctx):
    return string_match(D.manufacturer, D.manufacturer_norm, value, modifier)


def _model_match(value, modifier, ctx):
    return string_match(D.model_number, D.model_number_norm, value, modifier)


def _url_match(value, modifier, ctx):
    return uri_match(D.url, value, modifier)


def _device_name_match(value, modifier, ctx):
    return _exists(_N, string_match(_N.name, _N.name_norm, value, modifier))


def _udi_param(raw_col, norm_col):
    """(match, present, sort) for one of the two `udiCarrier` string parameters."""

    def match(value, modifier, ctx):
        return _exists(_U, string_match(raw_col, norm_col, value, modifier))

    def present(ctx):
        return _exists(_U, raw_col.is_not(None))

    return match, present, lambda: _child_sort(norm_col, _U)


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


# -- references held as columns: patient, organization (`owner`), location ------------------


def _column_ref(prefix: str, targets: tuple[str, ...]):
    """(match, present, chain, sort) for a Reference held as `{prefix}_*` columns on the device
    row."""
    ref, type_, id_ = (
        getattr(D, f"{prefix}_{part}") for part in ("reference", "type", "id")
    )
    ident_system, ident_value = (
        getattr(D, f"{prefix}_identifier_system"),
        getattr(D, f"{prefix}_identifier_value"),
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


# -- _include / _revinclude ----------------------------------------------------------------


async def _fetch(session, stmt) -> list:
    return list((await session.execute(stmt)).scalars().all())


def _include_column(prefix: str, resource_type: str):
    """_include of a reference held as columns: the rows of `resource_type` these devices
    point at."""

    async def fetch(session, ctx, devices):
        type_, id_ = f"{prefix}_type", f"{prefix}_id"
        ids = {
            getattr(d, id_)
            for d in devices
            if getattr(d, type_) == resource_type and getattr(d, id_)
        }
        if not ids:
            return []
        model, id_col = _model(resource_type)
        return await _fetch(
            session,
            select(model).where(model.tenant_id == ctx.tenant_id, id_col.in_(ids)),
        )

    return fetch


def revinclude_devices_via_column(prefix: str, resource_type: str, key):
    """_revinclude=Device:patient / :organization / :location - devices whose column reference
    points at one of these rows (matched on the public id `key(row)`). Declared on the registry
    of each target type."""

    async def fetch(session, ctx, rows):
        ids = {key(r) for r in rows}
        type_, id_ = getattr(D, f"{prefix}_type"), getattr(D, f"{prefix}_id")
        return await _fetch(
            session,
            select(D).where(
                D.tenant_id == ctx.tenant_id, type_ == resource_type, id_.in_(ids)
            ),
        )

    return fetch


def _register_kind() -> None:
    """How the search engine identifies and renders Device rows."""
    from app.fhir.mappers.device import to_fhir_device
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind("Device", lambda d: d.device_id, to_fhir_device, "devices")
    )


# -- registry ------------------------------------------------------------------------------

_STRING = frozenset({"exact", "contains", "missing"})
_REFERENCE = frozenset({"identifier", "missing"})
_IDENTIFIER_DOC = {
    "identifier": "`:identifier` — match the logical identifier of a target that has no resource here."
}


@cache
def device_search() -> SearchRegistry:
    _register_kind()
    key = lambda d: d.device_id

    def string(name, description, expression, match, column, sort, example):
        return SearchParam(
            name,
            "string",
            description,
            expression,
            match,
            lambda ctx: column.is_not(None),
            _STRING,
            sort=sort,
            example=example,
        )

    def column_ref(name, description, expression, prefix, targets, example):
        match, present, chain, sort = _column_ref(prefix, targets)
        reachable = [t for t in targets if t in _MODELED]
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
            chain_targets={t: _registry_of(t) for t in reachable},
            sort=sort,
            example=example,
            modifier_docs=_IDENTIFIER_DOC,
        )

    carrier_match, carrier_present, carrier_sort = _udi_param(
        _U.carrier_hrf, _U.carrier_hrf_norm
    )
    di_match, di_present, di_sort = _udi_param(
        _U.device_identifier, _U.device_identifier_norm
    )

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public device id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: D.device_id,
            example="630000",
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
            "device-name",
            "string",
            "A server defined search that may match any of the string fields in Device.deviceName or Device.type",
            "Device.deviceName.name | Device.type.coding.display | Device.type.text",
            _device_name_match,
            lambda ctx: _exists(_N),
            _STRING,
            sort=lambda: _child_sort(_N.name_norm, _N),
            example="Infusion pump",
        ),
        SearchParam(
            "identifier",
            "token",
            "Instance id from manufacturer, owner, and others",
            "Device.identifier",
            _identifier_match,
            lambda ctx: _exists(_I),
            frozenset({"text", "not", "of-type", "missing"}),
            sort=lambda: _child_sort(_I.value, _I),
            example="https://fhir-server.dev/fhir/identifier-system/asset-tag|PUMP-001",
            modifier_docs={
                "text": "`:text` — string search (starts-with) on Identifier.type.text / type.coding.display."
            },
        ),
        column_ref(
            "location",
            "A location, where the resource is found",
            "Device.location",
            "location",
            LOCATION_TYPES,
            "230000",
        ),
        string(
            "manufacturer",
            "The manufacturer of the device",
            "Device.manufacturer",
            _manufacturer_match,
            D.manufacturer,
            lambda: D.manufacturer_norm,
            "Acme Medical",
        ),
        string(
            "model",
            "The model of the device",
            "Device.modelNumber",
            _model_match,
            D.model_number,
            lambda: D.model_number_norm,
            "IP-200",
        ),
        column_ref(
            "organization",
            "The organization responsible for the device",
            "Device.owner",
            "owner",
            OWNER_TYPES,
            "190000",
        ),
        column_ref(
            "patient",
            "Patient information, if the resource is affixed to a person",
            "Device.patient",
            "patient",
            PATIENT_TYPES,
            "10001",
        ),
        SearchParam(
            "status",
            "token",
            "active | inactive | entered-in-error | unknown",
            "Device.status",
            _status_match,
            lambda ctx: D.status.is_not(None),
            frozenset({"not", "missing"}),
            sort=lambda: D.status,
            example="active",
        ),
        SearchParam(
            "type",
            "token",
            "The type of the device",
            "Device.type",
            _type_match,
            lambda ctx: _exists(_T),
            frozenset({"text", "not", "missing", "in", "not-in", "above", "below"}),
            sort=lambda: _child_sort(_T.code, _T),
            example="http://snomed.info/sct|430033006",
        ),
        SearchParam(
            "udi-carrier",
            "string",
            "UDI Barcode (RFID or other technology) string in HRF format",
            "Device.udiCarrier.carrierHRF",
            carrier_match,
            carrier_present,
            _STRING,
            sort=carrier_sort,
            example="(01)00844588003288",
        ),
        SearchParam(
            "udi-di",
            "string",
            "The udi Device Identifier (DI)",
            "Device.udiCarrier.deviceIdentifier",
            di_match,
            di_present,
            _STRING,
            sort=di_sort,
            example="00844588003288",
        ),
        SearchParam(
            "url",
            "uri",
            "Network address to contact device",
            "Device.url",
            _url_match,
            lambda ctx: D.url.is_not(None),
            frozenset({"below", "above", "missing"}),
            sort=lambda: D.url,
            example="https://fhir-server.dev/devices/pump-001",
        ),
    ]

    def column_includes(param, prefix, targets):
        return tuple(
            IncludeTarget("Device", param, t, _include_column(prefix, t))
            for t in targets
            if t in _MODELED
        )

    return SearchRegistry(
        resource_type="Device",
        params={p.name: p for p in params},
        # Σ elements in the R4 Device definition (beyond id/meta/implicitRules).
        summary_elements=frozenset({"udiCarrier", "status", "safety"}),
        # No element has a minimum cardinality of 1 in R4.
        mandatory_elements=frozenset(),
        includes=(
            *column_includes("location", "location", LOCATION_TYPES),
            *column_includes("organization", "owner", OWNER_TYPES),
            *column_includes("patient", "patient", PATIENT_TYPES),
        ),
        # The resources whose reference parameters can name a Device.
        revincludes=(
            *instance_charge_item_definition_revincludes(
                "Device", lambda x: x.device_id
            ),
            *column_document_manifest_revincludes(
                ("subject",), "subject", "Device", lambda x: x.device_id
            ),
            *reference_document_manifest_revincludes(
                ("author",), "Device", lambda x: x.device_id
            ),
            *message_header_revincludes(("target",), "Device", lambda x: x.device_id),
            *adverse_event_revincludes(("substance",), "Device", lambda x: x.device_id),
            *supply_request_revincludes(
                ("requester",), "Device", lambda x: x.device_id
            ),
            *request_group_revincludes(
                (
                    "author",
                    "participant",
                ),
                "Device",
                lambda x: x.device_id,
            ),
            *device_metric_revincludes(
                ("source", "parent"), "Device", lambda x: x.device_id
            ),
            *device_use_statement_revincludes(
                ("device",), "Device", lambda x: x.device_id
            ),
            *device_request_revincludes(
                (
                    "subject",
                    "device",
                    "requester",
                    "performer",
                ),
                "Device",
                lambda x: x.device_id,
            ),
            *media_revincludes(
                (
                    "subject",
                    "device",
                    "operator",
                ),
                "Device",
                lambda x: x.device_id,
            ),
            *imaging_study_revincludes(
                (
                    "subject",
                    "performer",
                ),
                "Device",
                lambda x: x.device_id,
            ),
            *explanation_of_benefit_revincludes(
                ("item-udi", "detail-udi", "subdetail-udi", "procedure-udi"),
                "Device",
                lambda x: x.device_id,
            ),
            *invoice_revincludes(("participant",), "Device", lambda x: x.device_id),
            *charge_item_revincludes(
                ("enterer", "performer-actor"), "Device", lambda x: x.device_id
            ),
            *account_revincludes(("subject",), "Device", lambda x: x.device_id),
            *claim_revincludes(
                ("item-udi", "detail-udi", "subdetail-udi", "procedure-udi"),
                "Device",
                lambda x: x.device_id,
            ),
            *audit_event_revincludes(
                ("agent", "source"), "Device", lambda x: x.device_id
            ),
            *column_list_revincludes(
                ("subject",), "subject", "Device", lambda x: x.device_id
            ),
            *column_list_revincludes(
                ("source",), "source", "Device", lambda x: x.device_id
            ),
            *reference_composition_revincludes(
                ("author",), "Device", lambda x: x.device_id
            ),
            *column_communication_revincludes(("sender",), "sender", "Device", key),
            *column_communication_request_revincludes(
                ("requester",), "requester", "Device", key
            ),
            *column_communication_request_revincludes(
                ("sender",), "sender", "Device", key
            ),
            *column_issue_revincludes(("author",), "author", "Device", key),
            *column_document_reference_revincludes(
                ("subject",), "subject", "Device", key
            ),
            *column_flag_revincludes(("author",), "author", "Device", key),
            *column_measure_report_revincludes(("subject",), "subject", "Device", key),
            *column_medication_request_revincludes(
                ("requester",), "requester", "Device", key
            ),
            *column_medication_request_revincludes(
                ("intended-performer",), "performer", "Device", key
            ),
            *column_observation_revincludes(("subject",), "subject", "Device", key),
            *column_observation_revincludes(("device",), "device", "Device", key),
            *column_questionnaire_response_revincludes(
                ("author",), "author", "Device", key
            ),
            *column_risk_revincludes(("performer",), "performer", "Device", key),
            *column_service_request_revincludes(
                ("requester",), "requester", "Device", key
            ),
            *column_service_request_revincludes(("subject",), "subject", "Device", key),
            *column_specimen_revincludes(("subject",), "subject", "Device", key),
            *column_task_revincludes(("owner",), "owner", "Device", key),
            *column_task_revincludes(("requester",), "requester", "Device", key),
            *reference_document_reference_revincludes("author", "Device", key),
            *reference_medication_administration_revincludes(
                "performer", "Device", key
            ),
            *reference_medication_administration_revincludes("device", "Device", key),
            *reference_medication_dispense_revincludes("performer", "Device", key),
            *reference_communication_revincludes(("recipient",), "Device", key),
            *reference_communication_request_revincludes(("recipient",), "Device", key),
            *reference_consent_revincludes(("actor",), "Device", key),
            *actor_schedule_revincludes("Device", key),
            *performer_care_plan_revincludes("Device", key),
            *member_group_revincludes("Device", key),
            *performer_service_request_revincludes("Device", key),
            *performer_procedure_revincludes("Device", key),
            *participant_revincludes("Device", key, ("actor",)),
            *actor_response_revincludes("Device", key, ("actor",)),
            *subject_report_revincludes("Device", key, ("subject",)),
        ),
        default_sort=lambda: [D.device_id.desc()],
    )
