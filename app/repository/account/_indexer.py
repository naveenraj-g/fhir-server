"""
FHIR Account document -> search index. The only write-side mapper.

Account's whole resource is stored verbatim in AccountModel.content; this module derives every
*other* column and child row from it - exactly the values the FHIR R4 Account search parameters
filter on (https://www.hl7.org/fhir/R4/account.html#search), nothing more. See AccountModel's
docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.fhir.search import normalize
from app.models.account import (
    OWNER_TYPES,
    SUBJECT_TYPES,
    AccountIdentifier,
    AccountStatus,
    AccountSubject,
    AccountToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


def _status(code: str | None) -> AccountStatus | None:
    """The enum member; None for an unknown code (only possible when validation is switched
    off), which the column cannot hold."""
    return next((s for s in AccountStatus if s.value == code), None)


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
    """Search columns on the account row itself."""
    period = document.get("servicePeriod")
    start, end = period_bounds(period) if period else (None, None)
    name = document.get("name")
    return {
        "status": _status(document.get("status")),
        "name": name,
        "name_norm": normalize(name),
        "service_period_start": start,
        "service_period_end": end,
        **_ref_columns("owner", document.get("owner"), OWNER_TYPES),
    }


def _subject_rows(document: dict) -> list:
    rows = []
    for ref in document.get("subject") or []:
        reference = ref.get("reference")
        identifier = ref.get("identifier") or {}
        if not (reference or identifier.get("value")):
            continue
        parsed = typed(reference, SUBJECT_TYPES)
        rows.append(
            AccountSubject(
                reference_reference=reference,
                reference_type=parsed[0] if parsed else None,
                reference_id=parsed[1] if parsed else None,
                reference_identifier_system=identifier.get("system"),
                reference_identifier_value=identifier.get("value"),
            )
        )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by AccountModel relationship name."""
    concept = document.get("type")
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(AccountIdentifier, identifier)
        ],
        "tokens": type_rows(partial(AccountToken, param="type"), concept)
        if concept
        else [],
        "subjects": _subject_rows(document),
    }
