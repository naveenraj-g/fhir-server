"""`_revinclude=BodyStructure:patient` declaration for the Patient registry, the one resource
a BodyStructure points at.

Kept in one neutral module that imports the BodyStructure registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def body_structure_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """BodyStructure:<param> - body structures whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.body_structure.search import (
                revinclude_body_structures,
            )

            return await revinclude_body_structures(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "BodyStructure", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
