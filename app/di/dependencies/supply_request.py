from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.supply_request import SupplyRequestService


@inject
def get_supply_request_service(
    service: SupplyRequestService = Depends(
        Provide[Container.supply_request.supply_request_service]
    ),
) -> SupplyRequestService:
    return service
