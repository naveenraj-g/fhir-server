"""
FHIR Invoice document -> search index. The only write-side mapper.

Invoice's whole resource is stored verbatim in InvoiceModel.content; this module derives every
*other* column and child row from it - exactly the values the FHIR R4 Invoice search parameters
filter on (https://www.hl7.org/fhir/R4/invoice.html#search), nothing more. See InvoiceModel's
docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.invoice import (
    ACCOUNT_TYPES,
    ACTOR_TYPES,
    CURRENCY_SYSTEM,
    ISSUER_TYPES,
    RECIPIENT_TYPES,
    SUBJECT_TYPES,
    InvoiceIdentifier,
    InvoiceParticipant,
    InvoiceStatus,
    InvoiceToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


def _status(code: str | None) -> InvoiceStatus | None:
    """The enum member for a status code; None for a missing or unknown one."""
    try:
        return InvoiceStatus(code) if code else None
    except ValueError:
        return None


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


def _money_columns(prefix: str, money: dict | None) -> dict:
    """A Money: the amount, and its currency as a code under urn:iso:std:iso:4217."""
    money = money or {}
    currency = money.get("currency")
    return {
        f"{prefix}_value": money.get("value"),
        f"{prefix}_system": CURRENCY_SYSTEM if currency else None,
        f"{prefix}_code": currency,
    }


def index_columns(document: dict) -> dict:
    """Search columns on the invoice row itself."""
    date = document.get("date")
    date_start, date_end = (
        period_bounds({"start": date, "end": date}) if date else (None, None)
    )
    return {
        "status": _status(document.get("status")),
        "date_start": date_start,
        "date_end": date_end,
        **_money_columns("total_net", document.get("totalNet")),
        **_money_columns("total_gross", document.get("totalGross")),
        **_ref_columns("subject", document.get("subject"), SUBJECT_TYPES),
        **_ref_columns("recipient", document.get("recipient"), RECIPIENT_TYPES),
        **_ref_columns("issuer", document.get("issuer"), ISSUER_TYPES),
        **_ref_columns("account", document.get("account"), ACCOUNT_TYPES),
    }


def _concept(param: str, concept: dict | None) -> list:
    return type_rows(partial(InvoiceToken, param=param), concept) if concept else []


def _token_rows(document: dict) -> list:
    rows = _concept("type", document.get("type"))
    for participant in document.get("participant") or []:
        rows += _concept("participant-role", participant.get("role"))
    return rows


def _participant_rows(document: dict) -> list:
    rows = []
    for participant in document.get("participant") or []:
        ref = participant.get("actor") or {}
        reference = ref.get("reference")
        identifier = ref.get("identifier") or {}
        if not (reference or identifier.get("value")):
            continue
        parsed = typed(reference, ACTOR_TYPES)
        rows.append(
            InvoiceParticipant(
                reference_reference=reference,
                reference_type=parsed[0] if parsed else None,
                reference_id=parsed[1] if parsed else None,
                reference_identifier_system=identifier.get("system"),
                reference_identifier_value=identifier.get("value"),
            )
        )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by InvoiceModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(InvoiceIdentifier, identifier)
        ],
        "tokens": _token_rows(document),
        "participants": _participant_rows(document),
    }
