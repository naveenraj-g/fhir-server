"""
FHIR DeviceMetric document -> search index. The only write-side mapper.

DeviceMetric's whole resource is stored verbatim in DeviceMetricModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4 DeviceMetric
search parameters filter on (https://www.hl7.org/fhir/R4/devicemetric.html#search), nothing
more. See DeviceMetricModel's docstring for the parameter -> storage table; the shared builders
are in app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.device_metric import (
    PARENT_TYPES,
    SOURCE_TYPES,
    DeviceMetricCategory,
    DeviceMetricIdentifier,
    DeviceMetricToken,
)
from app.repository._content_index import identifier_rows, type_rows

from ._shared import typed


def _member(enum, code: str | None):
    """The enum member for a code; None for a missing or unknown one."""
    return next((m for m in enum if m.value == code), None)


def _ref_columns(prefix: str, ref: dict | None, allowed: tuple[str, ...]) -> dict:
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    parsed = typed(reference, allowed)
    return {
        f"{prefix}_reference": reference,
        f"{prefix}_type": parsed[0] if parsed else None,
        f"{prefix}_id": parsed[1] if parsed else None,
        f"{prefix}_identifier_system": identifier.get("system"),
        f"{prefix}_identifier_value": identifier.get("value"),
    }


def index_columns(document: dict) -> dict:
    """Search columns on the device metric row itself."""
    return {
        "category": _member(DeviceMetricCategory, document.get("category")),
        **_ref_columns("source", document.get("source"), SOURCE_TYPES),
        **_ref_columns("parent", document.get("parent"), PARENT_TYPES),
    }


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by DeviceMetricModel relationship name."""
    concept = document.get("type")
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(DeviceMetricIdentifier, identifier)
        ],
        "tokens": type_rows(partial(DeviceMetricToken, param="type"), concept)
        if concept
        else [],
    }
