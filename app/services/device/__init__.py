from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["DeviceService"]


@trace_methods
class DeviceService(_CoreMixin):
    """All Device business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
