"""
FHIR DeviceRequest document -> search index. The only write-side mapper.

DeviceRequest's whole resource is stored verbatim in DeviceRequestModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4
DeviceRequest search parameters filter on
(https://www.hl7.org/fhir/R4/devicerequest.html#search), nothing more. See DeviceRequestModel's
docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.device_request import (
    DEVICE_TYPES,
    ENCOUNTER_TYPES,
    PERFORMER_TYPES,
    REFERENCE_TYPES,
    REQUESTER_TYPES,
    SUBJECT_TYPES,
    DeviceRequestIdentifier,
    DeviceRequestInstantiatesUri,
    DeviceRequestIntent,
    DeviceRequestReference,
    DeviceRequestStatus,
    DeviceRequestToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


def _member(enum, code: str | None):
    """The enum member for a code; None for a missing or unknown one."""
    return next((m for m in enum if m.value == code), None)


def _point(value: str | None):
    """The half-open range a dateTime covers at its written precision, or (None, None)."""
    return period_bounds({"start": value, "end": value}) if value else (None, None)


def _event_bounds(document: dict):
    """The range `event-date` reads: occurrenceDateTime or occurrencePeriod (a Timing is not
    part of R4's expression)."""
    if document.get("occurrenceDateTime"):
        return _point(document["occurrenceDateTime"])
    period = document.get("occurrencePeriod")
    return period_bounds(period) if period else (None, None)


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
    """Search columns on the device request row itself."""
    authored_start, authored_end = _point(document.get("authoredOn"))
    event_start, event_end = _event_bounds(document)
    group = document.get("groupIdentifier") or {}
    return {
        "status": _member(DeviceRequestStatus, document.get("status")),
        "intent": _member(DeviceRequestIntent, document.get("intent")),
        "authored_start": authored_start,
        "authored_end": authored_end,
        "event_start": event_start,
        "event_end": event_end,
        "group_identifier_system": group.get("system"),
        "group_identifier_value": group.get("value"),
        **_ref_columns("subject", document.get("subject"), SUBJECT_TYPES),
        **_ref_columns("encounter", document.get("encounter"), ENCOUNTER_TYPES),
        **_ref_columns("requester", document.get("requester"), REQUESTER_TYPES),
        **_ref_columns("performer", document.get("performer"), PERFORMER_TYPES),
        **_ref_columns("device", document.get("codeReference"), DEVICE_TYPES),
    }


def _reference_row(param: str, ref: dict | None):
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    if not (reference or identifier.get("value")):
        return None
    parsed = typed(reference, REFERENCE_TYPES[param])
    return DeviceRequestReference(
        param=param,
        reference_reference=reference,
        reference_type=parsed[0] if parsed else None,
        reference_id=parsed[1] if parsed else None,
        reference_identifier_system=identifier.get("system"),
        reference_identifier_value=identifier.get("value"),
    )


def _reference_rows(document: dict) -> list:
    found = [
        _reference_row(param, ref)
        for param, element in (
            ("based-on", "basedOn"),
            ("prior-request", "priorRequest"),
            ("insurance", "insurance"),
        )
        for ref in document.get(element) or []
    ]
    # instantiatesCanonical is a list of canonical URLs (strings), not References.
    found += [
        _reference_row("instantiates-canonical", {"reference": canonical})
        for canonical in document.get("instantiatesCanonical") or []
    ]
    return [row for row in found if row is not None]


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by DeviceRequestModel relationship name."""
    concept = document.get("codeCodeableConcept")
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(DeviceRequestIdentifier, identifier)
        ],
        "tokens": type_rows(partial(DeviceRequestToken, param="code"), concept)
        if concept
        else [],
        "references": _reference_rows(document),
        "instantiates_uris": [
            DeviceRequestInstantiatesUri(uri=uri)
            for uri in document.get("instantiatesUri") or []
            if uri
        ],
    }
