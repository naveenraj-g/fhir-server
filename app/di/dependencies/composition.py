from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.composition import CompositionService


@inject
def get_composition_service(
    service: CompositionService = Depends(
        Provide[Container.composition.composition_service]
    ),
) -> CompositionService:
    return service
