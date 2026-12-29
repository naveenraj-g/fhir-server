"""`_revinclude=DeviceDefinition:parent` for the DeviceDefinition registry itself: a DeviceDefinition
points at another through `parentDevice`.

Kept in one neutral module that imports the DeviceDefinition registry lazily, so the registries do
not import each other at load (same arrangement as `_account_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def device_definition_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """DeviceDefinition:<param> - device definitions whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.device_definition.search import (
                revinclude_device_definitions,
            )

            return await revinclude_device_definitions(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "DeviceDefinition", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
