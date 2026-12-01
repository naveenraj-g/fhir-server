"""`_revinclude=SupplyDelivery:...` declarations for the registries of the resources a
SupplyDelivery points at (`patient`, `supplier`, `receiver`).

Kept in one neutral module that imports the SupplyDelivery registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def supply_delivery_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """SupplyDelivery:<param> - supply deliveries whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.supply_delivery.search import (
                revinclude_supply_deliveries,
            )

            return await revinclude_supply_deliveries(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "SupplyDelivery", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
