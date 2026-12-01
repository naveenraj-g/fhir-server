from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.request_group import RequestGroupService


@inject
def get_request_group_service(
    service: RequestGroupService = Depends(
        Provide[Container.request_group.request_group_service]
    ),
) -> RequestGroupService:
    return service
