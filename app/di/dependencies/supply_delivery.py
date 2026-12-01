from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.supply_delivery import SupplyDeliveryService


@inject
def get_supply_delivery_service(
    service: SupplyDeliveryService = Depends(
        Provide[Container.supply_delivery.supply_delivery_service]
    ),
) -> SupplyDeliveryService:
    return service
