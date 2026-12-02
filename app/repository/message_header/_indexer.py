"""
FHIR MessageHeader document -> search index. The only write-side mapper.

MessageHeader's whole resource is stored verbatim in MessageHeaderModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4
MessageHeader search parameters filter on
(https://www.hl7.org/fhir/R4/messageheader.html#search), nothing more. See
MessageHeaderModel's docstring for the parameter -> storage table.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.fhir.search import normalize
from app.models.message_header import (
    AUTHOR_TYPES,
    RECEIVER_TYPES,
    SENDER_TYPES,
    TARGET_TYPES,
    MessageHeaderDestination,
    MessageHeaderFocus,
    MessageHeaderResponseCode,
)

from ._shared import any_typed, typed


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


def _event(document: dict) -> tuple[str | None, str | None]:
    """(system, code) of `event[x]`: a Coding keeps its system, a uri is the code alone."""
    coding = document.get("eventCoding")
    if isinstance(coding, dict):
        return coding.get("system"), coding.get("code")
    uri = document.get("eventUri")
    return (None, uri) if isinstance(uri, str) else (None, None)


def index_columns(document: dict) -> dict:
    """Search columns on the message header row itself."""
    response = document.get("response") or {}
    source = document.get("source") or {}
    event_system, event_code = _event(document)
    code = response.get("code")
    return {
        "event_system": event_system,
        "event_code": event_code,
        "response_code": next(
            (c for c in MessageHeaderResponseCode if c.value == code), None
        ),
        "response_identifier": response.get("identifier"),
        "source_name": source.get("name"),
        "source_name_norm": normalize(source.get("name")),
        "source_endpoint": source.get("endpoint"),
        **_ref_columns("sender", document.get("sender"), SENDER_TYPES),
        **_ref_columns("enterer", document.get("enterer"), AUTHOR_TYPES),
        **_ref_columns("author", document.get("author"), AUTHOR_TYPES),
        **_ref_columns("responsible", document.get("responsible"), SENDER_TYPES),
    }


def _destination_row(destination: dict) -> MessageHeaderDestination:
    name = destination.get("name")
    return MessageHeaderDestination(
        name=name,
        name_norm=normalize(name),
        endpoint=destination.get("endpoint"),
        **_ref_columns("receiver", destination.get("receiver"), RECEIVER_TYPES),
        **_ref_columns("target", destination.get("target"), TARGET_TYPES),
    )


def _focus_rows(document: dict) -> list:
    rows = []
    for ref in document.get("focus") or []:
        reference = ref.get("reference")
        identifier = ref.get("identifier") or {}
        if not (reference or identifier.get("value")):
            continue
        parsed = any_typed(reference)
        rows.append(
            MessageHeaderFocus(
                reference_reference=reference,
                reference_type=parsed[0] if parsed else None,
                reference_id=parsed[1] if parsed else None,
                reference_identifier_system=identifier.get("system"),
                reference_identifier_value=identifier.get("value"),
            )
        )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by MessageHeaderModel relationship name."""
    return {
        "destinations": [
            _destination_row(d) for d in document.get("destination") or []
        ],
        "focuses": _focus_rows(document),
    }
