from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.body_structure import BodyStructureService


@inject
def get_body_structure_service(
    service: BodyStructureService = Depends(
        Provide[Container.body_structure.body_structure_service]
    ),
) -> BodyStructureService:
    return service
