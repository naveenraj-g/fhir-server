"""`_revinclude=SupplyRequest:...` declarations for the registries of the resources a
SupplyRequest points at (`requester`, `subject`, `supplier`).

Kept in one neutral module that imports the SupplyRequest registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def supply_request_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """SupplyRequest:<param> - supply requests whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.supply_request.search import revinclude_supply_requests

            return await revinclude_supply_requests(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "SupplyRequest", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
