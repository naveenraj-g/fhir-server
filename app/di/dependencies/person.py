from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.person import PersonService


@inject
def get_person_service(
    service: PersonService = Depends(Provide[Container.person.person_service]),
) -> PersonService:
    return service
