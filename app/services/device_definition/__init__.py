from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["DeviceDefinitionService"]


@trace_methods
class DeviceDefinitionService(_CoreMixin):
    """All DeviceDefinition business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
