from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.device import DeviceService


@inject
def get_device_service(
    service: DeviceService = Depends(Provide[Container.device.device_service]),
) -> DeviceService:
    return service
