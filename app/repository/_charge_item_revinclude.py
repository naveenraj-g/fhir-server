"""`_revinclude=ChargeItem:...` declarations for the registries of the resources a ChargeItem
points at (`subject` / `patient`, `context`, `enterer`, `performer-actor`,
`performing-organization`, `requesting-organization`, `account`, `service`).

Kept in one neutral module that imports the ChargeItem registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def charge_item_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """ChargeItem:<param> - charge items whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.charge_item.search import revinclude_charge_items

            return await revinclude_charge_items(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget("ChargeItem", param, resource_type, fetcher(param), reverse=True)
        for param in params
    )
