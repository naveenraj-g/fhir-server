from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["VisionPrescriptionService"]


@trace_methods
class VisionPrescriptionService(_CoreMixin):
    """All VisionPrescription business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
