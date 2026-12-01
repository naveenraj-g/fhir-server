import re

from sqlalchemy.orm import selectinload

from app.models.person import PersonModel
from app.repository._reference_shared import _validate_reference

__all__ = ["INDEX_RELATIONSHIPS", "_validate_reference", "_with_relationships", "typed"]

# Relationship attributes the search index owns — every one is rebuilt on each write.
INDEX_RELATIONSHIPS = ("identifiers", "names", "telecoms", "addresses", "links")

# A relative reference, with an optional version (`Patient/1/_history/2`).
_REF = re.compile(
    r"^(?P<type>[A-Za-z]+)/(?P<id>\d+)(?:/_history/[A-Za-z0-9\-.]{1,64})?$"
)


def _with_relationships(stmt):
    """Eager-load the search-index child rows. Only needed when a write is
    about to replace them (patch_full) — reads never touch them, since every
    response is served straight from PersonModel.content."""
    return stmt.options(
        *(selectinload(getattr(PersonModel, rel)) for rel in INDEX_RELATIONSHIPS)
    )


def typed(reference: str | None, allowed: tuple[str, ...]) -> tuple[str, int] | None:
    """('Patient', 10001) for a relative `Type/<id>` whose type is in
    `allowed`; None for an absolute URL, a contained reference or any other
    shape (those match by their raw string only)."""
    match = _REF.match(reference or "")
    if match and match["type"] in allowed:
        return match["type"], int(match["id"])
    return None
