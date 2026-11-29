"""`_revinclude=Composition:...` declarations for the registries of the resources a Composition
points at (`subject` / `patient`: Patient; `encounter`: Encounter, EpisodeOfCare; `author` and
`attester`: the people, organizations and devices; `related-ref`: Composition).

Kept in one neutral module that imports the Composition registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def column_composition_revincludes(
    params: tuple[str, ...], prefix: str, resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Composition:<param> - compositions whose `prefix` column reference (`subject`,
    `encounter`) points at one of the matched rows of `resource_type`."""

    async def fetch(session, ctx, rows):
        from app.repository.composition.search import (
            revinclude_compositions_via_column,
        )

        return await revinclude_compositions_via_column(prefix, resource_type, key)(
            session, ctx, rows
        )

    return tuple(
        IncludeTarget("Composition", param, resource_type, fetch, reverse=True)
        for param in params
    )


def reference_composition_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Composition:author / :attester - compositions with a reference row of that parameter
    pointing at one of the matched rows of `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.composition.search import (
                revinclude_compositions_via_reference,
            )

            return await revinclude_compositions_via_reference(
                param, resource_type, key
            )(session, ctx, rows)

        return fetch

    return tuple(
        IncludeTarget("Composition", param, resource_type, fetcher(param), reverse=True)
        for param in params
    )


def related_composition_revincludes(key) -> tuple[IncludeTarget, ...]:
    """Composition:related-ref - compositions that relate to one of the matched compositions."""

    async def fetch(session, ctx, rows):
        from app.repository.composition.search import (
            revinclude_compositions_via_relation,
        )

        return await revinclude_compositions_via_relation(key)(session, ctx, rows)

    return (
        IncludeTarget("Composition", "related-ref", "Composition", fetch, reverse=True),
    )
