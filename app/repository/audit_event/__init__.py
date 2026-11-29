from app.core.logging import trace_methods
from app.repository.base import BaseRepository

from .core import _CoreMixin
from .full import _FullMixin

__all__ = ["AuditEventRepository"]


@trace_methods
class AuditEventRepository(_CoreMixin, _FullMixin, BaseRepository):
    """All AuditEvent DB I/O: reads and search (core.py), the create (full.py).
    There is no patch and no delete: audit records are append-only."""
