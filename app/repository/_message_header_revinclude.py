"""`_revinclude=MessageHeader:...` declarations for the registries of the resources a
MessageHeader points at (`sender`, `responsible`, `receiver`: Practitioner, PractitionerRole and
Organization; `author`, `enterer`: Practitioner and PractitionerRole; `target`: Device).

Kept in one neutral module that imports the MessageHeader registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def message_header_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """MessageHeader:<param> - message headers whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.message_header.search import (
                revinclude_message_headers,
            )

            return await revinclude_message_headers(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "MessageHeader", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
