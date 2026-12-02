"""
FHIR R4 Subscription search parameters
(https://www.hl7.org/fhir/R4/subscription.html#search) plus the common `_id` /
`_lastUpdated`, declared once for app.fhir.search: parsing, SQL, `_sort` and the OpenAPI docs
all come from subscription_search() below. A Subscription references no other resource, so
there is no chaining, `_include` or `_revinclude` (apart from `Provenance:target`, which every
registry has).

Each parameter's SQL reads only the search index (SubscriptionModel's columns and child table,
see its docstring) - never `content`.
"""

from __future__ import annotations

from functools import cache

from sqlalchemy import exists, false, func, literal, not_, or_, select, true

from app.fhir.search import MultiValueSort, SearchParam, SearchRegistry
from app.fhir.search.sql import date_match, string_match, token_condition, uri_match
from app.fhir.search.values import parse_token
from app.models.subscription import (
    SubscriptionChannelType,
    SubscriptionContact,
    SubscriptionModel,
    SubscriptionStatus,
)

S = SubscriptionModel
_Ct = SubscriptionContact
_STATUS_SYSTEM = "http://hl7.org/fhir/subscription-status"
_CHANNEL_SYSTEM = "http://hl7.org/fhir/subscription-channel-type"


def last_updated():
    return func.coalesce(S.updated_at, S.created_at)


def _id_match(value, modifier, ctx):
    token = parse_token(value)
    if (
        token.system or not (token.code or "").isdigit()
    ):  # ids are the numeric public id
        return false()
    return S.subscription_id == int(token.code)


def _enum_match(column, enum, system: str):
    """A `code` with a required binding: `code` or `system|code`; another system or `|code` (no
    system) never matches; an unknown code matches nothing (rather than failing the Postgres
    enum cast). `:not` negates."""

    def match(value, modifier, ctx):
        token = parse_token(value)
        if token.system is not None and token.system != system:
            condition = false()
        elif token.code is None:
            condition = column.is_not(None)
        else:
            try:
                condition = column == enum(token.code)
            except ValueError:
                condition = false()
        if modifier == "not":
            return or_(column.is_(None), not_(condition))
        return condition

    return match


def _payload_match(value, modifier, ctx):
    """`payload` is a token search over a plain code (the mime type): it matches the code only,
    so a `system|code` value (a string has no system) never matches."""
    token = parse_token(value)
    if token.system is not None or token.code is None:
        condition = false()
    else:
        condition = S.payload == token.code
    if modifier == "not":
        return or_(S.payload.is_(None), not_(condition))
    return condition


def _contact_match(value, modifier, ctx):
    """R4 token search on a ContactPoint: `code` matches `value`, the optional `system|` part
    matches `use`."""
    condition = exists(
        select(literal(1)).where(
            _Ct.subscription_pk == S.id,
            token_condition(_Ct.use, _Ct.value, parse_token(value)),
        )
    )
    return not_(condition) if modifier == "not" else condition


def _contact_present(ctx):
    return exists(select(literal(1)).where(_Ct.subscription_pk == S.id))


def _contact_sort():
    def agg(fn):
        return (
            select(fn(_Ct.value)).where(_Ct.subscription_pk == S.id).scalar_subquery()
        )

    return MultiValueSort(ascending=agg(func.min), descending=agg(func.max))


def _register_kind() -> None:
    """How the search engine identifies and renders Subscription rows."""
    from app.fhir.mappers.subscription import to_fhir_subscription
    from app.fhir.search.execute import ResourceKind, register_kind

    register_kind(
        ResourceKind(
            "Subscription",
            lambda s: s.subscription_id,
            to_fhir_subscription,
            "subscriptions",
        )
    )


# -- registry ------------------------------------------------------------------------------

_CODE = frozenset({"not", "missing"})
_STRING = frozenset({"exact", "contains", "missing"})


@cache
def subscription_search() -> SearchRegistry:
    _register_kind()

    params = [
        SearchParam(
            "_id",
            "token",
            "Logical id of the resource (the public subscription id)",
            "Resource.id",
            _id_match,
            lambda ctx: true(),
            frozenset({"not", "missing"}),
            sort=lambda: S.subscription_id,
            example="910000",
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
            "contact",
            "token",
            "Contact details for the subscription (ContactPoint.value; `use|value` also "
            "matches the use)",
            "Subscription.contact",
            _contact_match,
            _contact_present,
            _CODE,
            sort=_contact_sort,
            example="ops@fhir-server.dev",
        ),
        SearchParam(
            "criteria",
            "string",
            "The search rules used to determine when to send a notification",
            "Subscription.criteria",
            lambda v, m, ctx: string_match(S.criteria, S.criteria_norm, v, m),
            lambda ctx: S.criteria.is_not(None),
            _STRING,
            sort=lambda: S.criteria_norm,
            example="Observation?code=http://loinc.org|1975-2",
        ),
        SearchParam(
            "payload",
            "token",
            "The mime-type of the notification payload",
            "Subscription.channel.payload",
            _payload_match,
            lambda ctx: S.payload.is_not(None),
            _CODE,
            sort=lambda: S.payload,
            example="application/fhir+json",
        ),
        SearchParam(
            "status",
            "token",
            f"requested | active | error | off (system {_STATUS_SYSTEM})",
            "Subscription.status",
            _enum_match(S.status, SubscriptionStatus, _STATUS_SYSTEM),
            lambda ctx: S.status.is_not(None),
            _CODE,
            sort=lambda: S.status,
            example="active",
        ),
        SearchParam(
            "type",
            "token",
            f"rest-hook | websocket | email | sms | message (system {_CHANNEL_SYSTEM})",
            "Subscription.channel.type",
            _enum_match(S.channel_type, SubscriptionChannelType, _CHANNEL_SYSTEM),
            lambda ctx: S.channel_type.is_not(None),
            _CODE,
            sort=lambda: S.channel_type,
            example="rest-hook",
        ),
        SearchParam(
            "url",
            "uri",
            "The uri that will receive the notifications",
            "Subscription.channel.endpoint",
            lambda v, m, ctx: uri_match(S.channel_endpoint, v, m),
            lambda ctx: S.channel_endpoint.is_not(None),
            frozenset({"above", "below", "missing"}),
            sort=lambda: S.channel_endpoint,
            example="https://fhir-server.dev/hooks/observations",
            modifier_docs={
                "below": "`:below` — stored URLs that start with the value.",
                "above": "`:above` — stored URLs that are a prefix of the value.",
            },
        ),
    ]

    return SearchRegistry(
        resource_type="Subscription",
        params={p.name: p for p in params},
        # Σ elements in the R4 Subscription definition (beyond id/meta/implicitRules).
        summary_elements=frozenset(
            {"status", "contact", "end", "reason", "criteria", "error", "channel"}
        ),
        # Elements with min cardinality 1 in R4 - kept by _summary=text / _elements.
        mandatory_elements=frozenset({"status", "reason", "criteria", "channel"}),
        includes=(),
        revincludes=(),
        default_sort=lambda: [S.subscription_id.desc()],
    )
