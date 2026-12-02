from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["SubscriptionService"]


@trace_methods
class SubscriptionService(_CoreMixin):
    """All Subscription business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
