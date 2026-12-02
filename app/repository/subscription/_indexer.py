"""
FHIR Subscription document -> search index. The only write-side mapper.

Subscription's whole resource is stored verbatim in SubscriptionModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4 Subscription
search parameters filter on (https://www.hl7.org/fhir/R4/subscription.html#search), nothing
more. See SubscriptionModel's docstring for the parameter -> storage table.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.fhir.search import normalize
from app.models.subscription import (
    SubscriptionChannelType,
    SubscriptionContact,
    SubscriptionStatus,
)


def _member(enum, code: str | None):
    """The enum member for a code; None for a missing or unknown one (only possible when
    validation is switched off), which the column cannot hold."""
    return next((m for m in enum if m.value == code), None)


def index_columns(document: dict) -> dict:
    """Search columns on the subscription row itself."""
    channel = document.get("channel") or {}
    criteria = document.get("criteria")
    return {
        "status": _member(SubscriptionStatus, document.get("status")),
        "channel_type": _member(SubscriptionChannelType, channel.get("type")),
        "criteria": criteria,
        "criteria_norm": normalize(criteria),
        "payload": channel.get("payload"),
        "channel_endpoint": channel.get("endpoint"),
    }


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by SubscriptionModel relationship name."""
    return {
        "contacts": [
            SubscriptionContact(
                system=contact.get("system"),
                value=contact["value"],
                use=contact.get("use"),
            )
            for contact in document.get("contact") or []
            if contact.get("value")
        ],
    }
