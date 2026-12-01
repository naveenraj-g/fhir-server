"""`_revinclude=DeviceUseStatement:...` declarations for the registries of the resources a
DeviceUseStatement points at (`subject` / `patient`, `device`).

Kept in one neutral module that imports the DeviceUseStatement registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def device_use_statement_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """DeviceUseStatement:<param> - device use statements whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.device_use_statement.search import (
                revinclude_device_use_statements,
            )

            return await revinclude_device_use_statements(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "DeviceUseStatement", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
