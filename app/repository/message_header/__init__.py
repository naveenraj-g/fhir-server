from app.core.logging import trace_methods
from app.repository.base import BaseRepository

from .core import _CoreMixin
from .full import _FullMixin

__all__ = ["MessageHeaderRepository"]


@trace_methods
class MessageHeaderRepository(_CoreMixin, _FullMixin, BaseRepository):
    """All MessageHeader DB I/O: reads and search (core.py), writes (full.py)."""
