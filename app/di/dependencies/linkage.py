from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.linkage import LinkageService


@inject
def get_linkage_service(
    service: LinkageService = Depends(Provide[Container.linkage.linkage_service]),
) -> LinkageService:
    return service
