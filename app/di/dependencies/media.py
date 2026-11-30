from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.media import MediaService


@inject
def get_media_service(
    service: MediaService = Depends(Provide[Container.media.media_service]),
) -> MediaService:
    return service
