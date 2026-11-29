"""`_revinclude=Device:...` declarations for the registries of the resources a Device points at
(`patient`: Patient; `organization`: its owner; `location`: Location).

Kept in one neutral module that imports the Device registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def column_device_revincludes(
    params: tuple[str, ...], prefix: str, resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Device:<param> - devices whose `prefix` column reference (`patient`, `owner`,
    `location`) points at one of the matched rows of `resource_type`."""

    async def fetch(session, ctx, rows):
        from app.repository.device.search import revinclude_devices_via_column

        return await revinclude_devices_via_column(prefix, resource_type, key)(
            session, ctx, rows
        )

    return tuple(
        IncludeTarget("Device", param, resource_type, fetch, reverse=True)
        for param in params
    )
