"""`_revinclude=NutritionOrder:...` declarations for the registries of the resources a
NutritionOrder points at (`patient`, `encounter`, `provider`).

Kept in one neutral module that imports the NutritionOrder registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def nutrition_order_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """NutritionOrder:<param> - nutrition orders whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.nutrition_order.search import (
                revinclude_nutrition_orders,
            )

            return await revinclude_nutrition_orders(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "NutritionOrder", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
