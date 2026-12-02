"""SubscriptionModel row -> FHIR R4 Subscription. The only
read-side mapper.

The resource is stored whole in SubscriptionModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.subscription import SubscriptionModel


def to_fhir_subscription(subscription: SubscriptionModel) -> dict:
    return content_resource(
        "Subscription",
        subscription.subscription_id,
        subscription,
    )
