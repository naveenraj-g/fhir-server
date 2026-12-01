"""SupplyDeliveryModel row -> FHIR R4 SupplyDelivery. The only
read-side mapper.

The resource is stored whole in SupplyDeliveryModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.supply_delivery import SupplyDeliveryModel


def to_fhir_supply_delivery(supply_delivery: SupplyDeliveryModel) -> dict:
    return content_resource(
        "SupplyDelivery",
        supply_delivery.supply_delivery_id,
        supply_delivery,
    )
