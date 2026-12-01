from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.adverse_event import AdverseEventService


@inject
def get_adverse_event_service(
    service: AdverseEventService = Depends(
        Provide[Container.adverse_event.adverse_event_service]
    ),
) -> AdverseEventService:
    return service
