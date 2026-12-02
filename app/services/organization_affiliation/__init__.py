from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["OrganizationAffiliationService"]


@trace_methods
class OrganizationAffiliationService(_CoreMixin):
    """All OrganizationAffiliation business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
