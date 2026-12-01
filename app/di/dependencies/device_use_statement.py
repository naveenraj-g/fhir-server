from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.device_use_statement import DeviceUseStatementService


@inject
def get_device_use_statement_service(
    service: DeviceUseStatementService = Depends(
        Provide[Container.device_use_statement.device_use_statement_service]
    ),
) -> DeviceUseStatementService:
    return service
