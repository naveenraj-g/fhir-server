from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.message_header import MessageHeaderService


@inject
def get_message_header_service(
    service: MessageHeaderService = Depends(
        Provide[Container.message_header.message_header_service]
    ),
) -> MessageHeaderService:
    return service
