import re

from sqlalchemy.orm import selectinload

from app.models.substance import SubstanceModel

# Relationship attributes the search index owns - every one is rebuilt on each write.
INDEX_RELATIONSHIPS = (
    "identifiers",
    "container_identifiers",
    "tokens",
    "instances",
    "references",
)

_REF = re.compile(r"^(?P<type>[A-Za-z]+)/(?P<id>\d+)$")


def _with_relationships(stmt):
    """Eager-load the search-index child rows. Only needed when a write is about to replace them
    (patch_full) - reads never touch them, since every response is served straight from
    SubstanceModel.content."""
    return stmt.options(
        *(selectinload(getattr(SubstanceModel, rel)) for rel in INDEX_RELATIONSHIPS)
    )


def typed(reference: str | None, allowed: tuple[str, ...]) -> tuple[str, int] | None:
    """('Substance', 640000) for a relative `Type/<id>` whose type is in `allowed`; None for an
    absolute URL, a contained reference or any other shape (those match by their raw string
    only)."""
    match = _REF.match(reference or "")
    if match and match["type"] in allowed:
        return match["type"], int(match["id"])
    return None
