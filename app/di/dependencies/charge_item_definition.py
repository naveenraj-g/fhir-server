from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.charge_item_definition import ChargeItemDefinitionService


@inject
def get_charge_item_definition_service(
    service: ChargeItemDefinitionService = Depends(
        Provide[Container.charge_item_definition.charge_item_definition_service]
    ),
) -> ChargeItemDefinitionService:
    return service
