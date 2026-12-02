from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.basic import BasicService


@inject
def get_basic_service(
    service: BasicService = Depends(Provide[Container.basic.basic_service]),
) -> BasicService:
    return service
