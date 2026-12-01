from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.nutrition_order import NutritionOrderService


@inject
def get_nutrition_order_service(
    service: NutritionOrderService = Depends(
        Provide[Container.nutrition_order.nutrition_order_service]
    ),
) -> NutritionOrderService:
    return service
