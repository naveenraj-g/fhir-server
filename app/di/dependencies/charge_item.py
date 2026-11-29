from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.charge_item import ChargeItemService


@inject
def get_charge_item_service(
    service: ChargeItemService = Depends(
        Provide[Container.charge_item.charge_item_service]
    ),
) -> ChargeItemService:
    return service
