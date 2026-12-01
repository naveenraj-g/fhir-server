"""NutritionOrderModel row -> FHIR R4 NutritionOrder. The only
read-side mapper.

The resource is stored whole in NutritionOrderModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.nutrition_order import NutritionOrderModel


def to_fhir_nutrition_order(nutrition_order: NutritionOrderModel) -> dict:
    return content_resource(
        "NutritionOrder",
        nutrition_order.nutrition_order_id,
        nutrition_order,
    )
