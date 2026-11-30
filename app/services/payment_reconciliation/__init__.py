from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["PaymentReconciliationService"]


@trace_methods
class PaymentReconciliationService(_CoreMixin):
    """All PaymentReconciliation business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
