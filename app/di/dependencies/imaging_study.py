from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.imaging_study import ImagingStudyService


@inject
def get_imaging_study_service(
    service: ImagingStudyService = Depends(
        Provide[Container.imaging_study.imaging_study_service]
    ),
) -> ImagingStudyService:
    return service
