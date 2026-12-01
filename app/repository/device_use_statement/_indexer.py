"""
FHIR DeviceUseStatement document -> search index. The only write-side mapper.

DeviceUseStatement's whole resource is stored verbatim in DeviceUseStatementModel.content; this
module derives every *other* column and child row from it - exactly the values the FHIR R4
DeviceUseStatement search parameters filter on
(https://www.hl7.org/fhir/R4/deviceusestatement.html#search), nothing more. See
DeviceUseStatementModel's docstring for the parameter -> storage table; the shared builders are
in app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.models.device_use_statement import (
    DEVICE_TYPES,
    SUBJECT_TYPES,
    DeviceUseStatementIdentifier,
)
from app.repository._content_index import identifier_rows

from ._shared import typed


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
    """Search columns on the device use statement row itself."""
    return {
        **_ref_columns("subject", document.get("subject"), SUBJECT_TYPES),
        **_ref_columns("device", document.get("device"), DEVICE_TYPES),
    }


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by DeviceUseStatementModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(DeviceUseStatementIdentifier, identifier)
        ],
    }
