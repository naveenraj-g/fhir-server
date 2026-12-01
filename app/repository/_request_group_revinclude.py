"""`_revinclude=RequestGroup:...` declarations for the registries of the resources a
RequestGroup points at (`subject` / `patient`, `encounter`, `author`, `participant`).

Kept in one neutral module that imports the RequestGroup registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def request_group_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """RequestGroup:<param> - request groups whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.request_group.search import revinclude_request_groups

            return await revinclude_request_groups(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "RequestGroup", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
