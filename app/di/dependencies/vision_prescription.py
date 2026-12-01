from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.vision_prescription import VisionPrescriptionService


@inject
def get_vision_prescription_service(
    service: VisionPrescriptionService = Depends(
        Provide[Container.vision_prescription.vision_prescription_service]
    ),
) -> VisionPrescriptionService:
    return service
