from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.list_resource import ListService


@inject
def get_list_resource_service(
    service: ListService = Depends(
        Provide[Container.list_resource.list_resource_service]
    ),
) -> ListService:
    return service
