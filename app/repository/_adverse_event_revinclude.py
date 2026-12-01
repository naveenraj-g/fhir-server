"""`_revinclude=AdverseEvent:...` declarations for the registries of the resources a
AdverseEvent points at (`subject`, `recorder`, `location`, `resultingcondition`, `substance`).

Kept in one neutral module that imports the AdverseEvent registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def adverse_event_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """AdverseEvent:<param> - adverse events whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.adverse_event.search import revinclude_adverse_events

            return await revinclude_adverse_events(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "AdverseEvent", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
