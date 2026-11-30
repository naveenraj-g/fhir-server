"""`_revinclude=Media:...` declarations for the registries of the resources a Media points at
(`subject` / `patient`, `encounter`, `operator`, `device`, `based-on`).

Kept in one neutral module that imports the Media registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def media_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Media:<param> - media records whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.media.search import revinclude_media

            return await revinclude_media(param, resource_type, key)(session, ctx, rows)

        return fetch

    return tuple(
        IncludeTarget("Media", param, resource_type, fetcher(param), reverse=True)
        for param in params
    )
