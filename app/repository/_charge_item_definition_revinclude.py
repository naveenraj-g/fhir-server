"""`_revinclude=ChargeItemDefinition:instance` declarations for the registries of the resources a
ChargeItemDefinition's `instance` can name: Medication, Substance, Device, ActivityDefinition,
PlanDefinition and HealthcareService (DeviceDefinition is not a resource of this server).

Kept in one neutral module that imports the ChargeItemDefinition registry lazily, so the
registries do not import each other at load (same arrangement as `_account_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def instance_charge_item_definition_revincludes(
    resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """ChargeItemDefinition:instance - the definitions whose `instance` names one of the matched
    rows of `resource_type`."""

    async def fetch(session, ctx, rows):
        from app.repository.charge_item_definition.search import (
            revinclude_charge_item_definitions,
        )

        return await revinclude_charge_item_definitions("instance", resource_type, key)(
            session, ctx, rows
        )

    return (
        IncludeTarget(
            "ChargeItemDefinition", "instance", resource_type, fetch, reverse=True
        ),
    )
