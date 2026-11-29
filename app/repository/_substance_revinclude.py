"""`_revinclude=Substance:substance-reference` (a Substance made of another Substance).

Kept in one neutral module that imports the Substance registry lazily, so it can be declared the
same way as every other reverse include (see `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def reference_substance_revincludes(
    resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Substance:substance-reference - substances with an ingredient pointing at one of the
    matched rows of `resource_type` (a Substance)."""

    async def fetch(session, ctx, rows):
        from app.repository.substance.search import revinclude_substances_via_reference

        return await revinclude_substances_via_reference(resource_type, key)(
            session, ctx, rows
        )

    return (
        IncludeTarget(
            "Substance", "substance-reference", resource_type, fetch, reverse=True
        ),
    )
