import re

# A relative reference, with an optional version (`Observation/1/_history/2`).
_REF = re.compile(
    r"^(?P<type>[A-Za-z]+)/(?P<id>\d+)(?:/_history/[A-Za-z0-9\-.]{1,64})?$"
)


def typed(reference: str | None, allowed: tuple[str, ...]) -> tuple[str, int] | None:
    """('Patient', 10001) for a relative `Type/<id>` (versioned or not) whose type is in
    `allowed`; None for an absolute URL, a contained reference or any other shape (those match by
    their raw string only)."""
    match = _REF.match(reference or "")
    if match and match["type"] in allowed:
        return match["type"], int(match["id"])
    return None
