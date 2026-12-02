from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.library import LibraryService


@inject
def get_library_service(
    service: LibraryService = Depends(Provide[Container.library.library_service]),
) -> LibraryService:
    return service
