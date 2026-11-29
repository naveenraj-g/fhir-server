from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.substance import SubstanceService


@inject
def get_substance_service(
    service: SubstanceService = Depends(Provide[Container.substance.substance_service]),
) -> SubstanceService:
    return service
