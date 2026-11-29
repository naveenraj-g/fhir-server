"""ChargeItemDefinitionModel row -> FHIR R4 ChargeItemDefinition. The only
read-side mapper.

The resource is stored whole in ChargeItemDefinitionModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.charge_item_definition import ChargeItemDefinitionModel


def to_fhir_charge_item_definition(
    charge_item_definition: ChargeItemDefinitionModel,
) -> dict:
    return content_resource(
        "ChargeItemDefinition",
        charge_item_definition.charge_item_definition_id,
        charge_item_definition,
    )
