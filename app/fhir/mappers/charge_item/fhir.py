"""ChargeItemModel row -> FHIR R4 ChargeItem. The only
read-side mapper.

The resource is stored whole in ChargeItemModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.charge_item import ChargeItemModel


def to_fhir_charge_item(charge_item: ChargeItemModel) -> dict:
    return content_resource("ChargeItem", charge_item.charge_item_id, charge_item)
