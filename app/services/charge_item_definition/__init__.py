from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["ChargeItemDefinitionService"]


@trace_methods
class ChargeItemDefinitionService(_CoreMixin):
    """All ChargeItemDefinition business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
