"""FHIR R4 conformance for `to_fhir_subscription()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Subscription is stored content-based: the resource lives whole in SubscriptionModel.content, and
to_fhir_subscription() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.subscription import to_fhir_subscription
from app.models.subscription import SubscriptionModel
from tests.integration.subscription.support import full_body, subscription_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.subscription_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in subscription_body().items() if k != "resourceType"}
FULL = {k: v for k, v in full_body().items() if k != "resourceType"}
STATUSES = ("requested", "active", "error", "off")
CHANNELS = ("rest-hook", "websocket", "email", "sms", "message")


def _subscription(content: dict, **overrides) -> SubscriptionModel:
    fields = {
        "subscription_id": 910000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return SubscriptionModel(**fields)


CASES = {
    "minimal": _subscription(BASE),
    "full": _subscription(FULL),
    "updated_by_and_updated_at": _subscription(BASE, updated_by="u-2", updated_at=D),
    **{f"status_{s}": _subscription({**BASE, "status": s}) for s in STATUSES},
    **{
        f"channel_{c}": _subscription({**BASE, "channel": {"type": c}})
        for c in CHANNELS
    },
    # every optional element of the full document on its own
    **{
        f"element_{name}": _subscription({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE or name in ("channel", "criteria")
    },
}


@pytest.mark.parametrize("name", CASES)
def test_subscription_is_valid_r4(name):
    assert_valid(pb2.Subscription, to_fhir_subscription(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_subscription(_subscription(FULL))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == FULL
    assert served["resourceType"] == "Subscription"
    assert served["id"] == "910000"


def _without(name: str) -> dict:
    return {k: v for k, v in BASE.items() if k != name}


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "paused"}),
        ("bad channel type", {**BASE, "channel": {"type": "pigeon"}}),
        ("missing status", _without("status")),
        ("missing reason", _without("reason")),
        ("missing criteria", _without("criteria")),
        ("missing channel", _without("channel")),
        (
            "channel without a type",
            {**BASE, "channel": {"endpoint": "https://x.dev/h"}},
        ),
        ("misspelled element", {**BASE, "topic": "x"}),
        ("channel as a string", {**BASE, "channel": "rest-hook"}),
        ("bad end instant", {**BASE, "end": "tomorrow"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Subscription", "id": "910000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Subscription, validate=True
        )
