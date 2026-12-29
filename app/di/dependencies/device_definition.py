from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.device_definition import DeviceDefinitionService


@inject
def get_device_definition_service(
    service: DeviceDefinitionService = Depends(
        Provide[Container.device_definition.device_definition_service]
    ),
) -> DeviceDefinitionService:
    return service
