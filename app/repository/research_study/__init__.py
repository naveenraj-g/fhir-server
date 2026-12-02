from app.core.logging import trace_methods
from app.repository.base import BaseRepository

from .core import _CoreMixin
from .full import _FullMixin

__all__ = ["ResearchStudyRepository"]


@trace_methods
class ResearchStudyRepository(_CoreMixin, _FullMixin, BaseRepository):
    """All ResearchStudy DB I/O: reads and search (core.py), writes (full.py)."""
