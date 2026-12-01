from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["DeviceRequestService"]


@trace_methods
class DeviceRequestService(_CoreMixin):
    """All DeviceRequest business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
