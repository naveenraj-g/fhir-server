"""`_revinclude=DeviceRequest:...` declarations for the registries of the resources a
DeviceRequest points at (`subject` / `patient`, `encounter`, `requester`, `performer`,
`device`, `insurance`).

Kept in one neutral module that imports the DeviceRequest registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def device_request_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """DeviceRequest:<param> - device requests whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.device_request.search import revinclude_device_requests

            return await revinclude_device_requests(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "DeviceRequest", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
