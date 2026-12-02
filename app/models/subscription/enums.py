from enum import Enum


class SubscriptionStatus(str, Enum):
    """Subscription.status (SubscriptionStatus, required) - stored by value."""

    requested = "requested"
    active = "active"
    error = "error"
    off = "off"


class SubscriptionChannelType(str, Enum):
    """Subscription.channel.type (SubscriptionChannelType, required) - stored by value."""

    rest_hook = "rest-hook"
    websocket = "websocket"
    email = "email"
    sms = "sms"
    message = "message"
