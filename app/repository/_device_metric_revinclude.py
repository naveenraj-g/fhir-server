"""`_revinclude=DeviceMetric:...` declarations for the Device registry, which a DeviceMetric
points at (`source`, `parent`).

Kept in one neutral module that imports the DeviceMetric registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def device_metric_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """DeviceMetric:<param> - device metrics whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.device_metric.search import revinclude_device_metrics

            return await revinclude_device_metrics(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "DeviceMetric", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
